from __future__ import annotations

import importlib
import time
from dataclasses import dataclass
from logging import Logger
from pathlib import Path
from typing import Any

from ..api.raw_file_service import RawFileUploadService
from ..raw_parser import get_raw_file_parser, RawFileInvalidError, RawFileNotSupportedError
from ...db.engine import DatabaseManager
from .base import BaseCloudStorageDriver, RemoteCloudFile


@dataclass
class CloudSyncResult:
    remote_path: str
    status: str
    message: str
    file_id: int | None = None
    duplicate: bool | None = None


def load_cloud_driver_from_config(driver_config: dict[str, Any], logger: Logger) -> BaseCloudStorageDriver:
    if not driver_config:
        raise ValueError("Missing cloud driver configuration")

    module = driver_config.get("module")
    class_name = driver_config.get("class")
    driver_type = driver_config.get("type")

    if module is None and driver_type is None:
        raise ValueError("Cloud driver config must contain either 'module' or 'type'.")

    if module is None:
        module = f"swim_mcp.services.cloud.{driver_type}"
    if class_name is None:
        class_name = (
            f"{driver_type.title().replace('_', '')}Driver"
            if driver_type
            else "CloudStorageDriver"
        )

    try:
        imported = importlib.import_module(module)
    except Exception as exc:
        raise ImportError(f"Unable to import cloud driver module '{module}': {exc}") from exc

    driver_cls = getattr(imported, class_name, None)
    if driver_cls is None:
        raise AttributeError(
            f"Cloud driver class '{class_name}' not found in module '{module}'."
        )

    options = driver_config.get("options", {}) or {}
    if not isinstance(options, dict):
        raise ValueError("Cloud driver 'options' must be a mapping.")

    return driver_cls(options, logger)


class CloudSyncService:
    def __init__(
        self,
        driver: BaseCloudStorageDriver,
        upload_service: RawFileUploadService,
        db_manager: DatabaseManager,
        file_owner: str,
        logger: Logger,
    ):
        self.driver = driver
        self.upload_service = upload_service
        self.db_manager = db_manager
        self.file_owner = file_owner or "cloud-sync"
        self.logger = logger

    def sync_once(self) -> list[CloudSyncResult]:
        self.logger.info("Starting cloud sync with driver %s", self.driver.__class__.__name__)
        self.driver.authorize()
        remote_files = self.driver.list_files()
        results: list[CloudSyncResult] = []

        for remote_file in remote_files:
            if not self._is_supported_file(remote_file.name):
                self.logger.debug("Skipping unsupported remote file %s", remote_file.remote_path)
                continue

            results.append(self._process_remote_file(remote_file))

        self.logger.info("Cloud sync finished: %d files processed", len(results))
        return results

    def _process_remote_file(self, remote_file: RemoteCloudFile) -> CloudSyncResult:
        self.logger.info("Processing remote file %s", remote_file.remote_path)
        try:
            content = self.driver.download_file(remote_file.remote_path)
            if not content:
                return CloudSyncResult(
                    remote_path=remote_file.remote_path,
                    status="skipped",
                    message="Downloaded content is empty",
                )

            parser = get_raw_file_parser(remote_file.name)
            file_meta = parser.get_file_metadata_from_content(content)
            if not getattr(file_meta, "swim_record_date", None):
                return CloudSyncResult(
                    remote_path=remote_file.remote_path,
                    status="failed",
                    message="Cannot extract swim_record_date from content",
                )

            with self.db_manager.write_session() as session:
                existing = self.upload_service.find_existing_metadata(
                    session,
                    file_owner=self.file_owner,
                    swim_record_date=file_meta.swim_record_date,
                    file_type=file_meta.file_type,
                )

                if existing and existing.file_hash == file_meta.file_hash:
                    self.logger.info(
                        "Remote file already exists and is identical: %s", remote_file.remote_path
                    )
                    return CloudSyncResult(
                        remote_path=remote_file.remote_path,
                        status="duplicate",
                        duplicate=True,
                        message="Remote file already synchronized",
                        file_id=existing.file_id,
                    )

                storage_path, safe_name = self.upload_service.save_uploaded_file(
                    content,
                    file_meta,
                    self.file_owner,
                )

                record = self.upload_service.upsert_file_metadata(
                    session,
                    file_meta=file_meta,
                    file_owner=self.file_owner,
                    storage_path=storage_path,
                    file_name=safe_name,
                )

            return CloudSyncResult(
                remote_path=remote_file.remote_path,
                status="synced",
                message="Downloaded and recorded file successfully",
                file_id=record.file_id,
                duplicate=False,
            )
        except RawFileNotSupportedError as exc:
            self.logger.warning("Unsupported file format for %s: %s", remote_file.remote_path, exc)
            return CloudSyncResult(
                remote_path=remote_file.remote_path,
                status="skipped",
                message=str(exc),
            )
        except Exception as exc:
            self.logger.exception("Failed to sync remote file %s: %s", remote_file.remote_path, exc)
            return CloudSyncResult(
                remote_path=remote_file.remote_path,
                status="failed",
                message=str(exc),
            )

    def _is_supported_file(self, filename: str) -> bool:
        suffix = Path(filename).suffix.lower()
        return suffix in {".fit", ".json"}
