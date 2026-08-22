from __future__ import annotations

import importlib
from dataclasses import dataclass
from logging import Logger
from typing import Any

from ..api.raw_file_service import RawFileUploadService, BatchUpsertMetadata
from ..raw_parser import get_raw_file_parser, check_raw_file, RawFileNotSupportedError, RawFileInvalidError
from ...db.engine import DatabaseManager
from ...db.enums import ParseStatusEnum
from .base import BaseCloudStorageDriver, RemoteCloudFile


@dataclass
class CloudSyncResult:
    remote_file: RemoteCloudFile
    status: str
    message: str
    file_meta: BatchUpsertMetadata| None = None
    duplicate: bool | None = None


def load_cloud_driver_from_config(
    driver_config: dict[str, Any],
    logger: Logger,
    raw_file_layer_dir: str | None = None,
) -> BaseCloudStorageDriver:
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

    if raw_file_layer_dir is not None:
        options = {**options, "raw_file_layer_dir": raw_file_layer_dir}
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
        self.file_owner = file_owner or "unknown"
        self.logger = logger

    def sync_once(self) -> list[CloudSyncResult]:
        self.logger.info("Starting cloud sync with driver %s", self.driver.__class__.__name__)
        self.driver.authorize()
        results: list[CloudSyncResult] = []
        for remote_files in self.driver.list_files():
            # 按一定批次处理，避免一次性加载过多文件导致内存压力过大
            self.logger.info(f"Fetched {len(remote_files)} remote files for processing...")
            batch_results: list[CloudSyncResult] = []
            upsert_metas: list[BatchUpsertMetadata] = []
            for remote_file in remote_files:
                # 每批次一个个处理：下载-解析。之后再批次处理入库，最后再批次处理归档。这样可以最大程度保证每个步骤的稳定性和可控性。
                if not check_raw_file(remote_file.name):
                    self.logger.warning("Skipping unsupported remote file %s", remote_file.remote_path)
                    continue
                # 处理单个远程文件，返回处理结果
                _sync_result = self._process_remote_file(remote_file)
                if _sync_result.status == "synced" and not _sync_result.duplicate:
                    upsert_metas.append(_sync_result.file_meta)
                batch_results.append(_sync_result)
            
            # 批写入文件元数据
            if upsert_metas:
                with self.db_manager.write_session() as session:
                    rs =self.upload_service.batch_upsert_metadata(session, upsert_metas)
                    self.logger.info(
                        "Bulk file metadata save summary: total=%d processed=%d skipped=%d",
                        rs.expected_total,
                        rs.processed,
                        rs.skipped
                    )
            
            # 归档远程文件
            for _sr in batch_results:
                _archive_result =self.driver.archive_file(_sr.remote_file, _sr.status)
                if _archive_result.success:
                    self.logger.info(_archive_result.message)
                else:
                    self.logger.warning(_archive_result.message)
            results += batch_results

        self.logger.info("Cloud sync finished: %d files processed", len(results))
        return results

    def _process_remote_file(self, remote_file: RemoteCloudFile) -> CloudSyncResult:
        """处理单个远程文件：下载-解析-保存。返回处理结果。"""
        self.logger.info("Processing remote file %s", remote_file.remote_path)
        try:
            content = self.driver.download_file(remote_file)
            if not content:
                self.logger.warning("Downloaded content is empty for remote file %s", remote_file.remote_path)
                return CloudSyncResult(
                    remote_file=remote_file,
                    status="skipped",
                    message="Downloaded content is empty",
                )

            parser = get_raw_file_parser(remote_file.name)
            file_meta = parser.get_file_metadata_from_content(content)
            if not getattr(file_meta, "swim_record_date", None):
                self.logger.warning("Missing swim_record_date in metadata for file %s", remote_file.remote_path)
                return CloudSyncResult(
                    remote_file=remote_file,
                    status="failed",
                    message="Cannot extract swim_record_date from content",
                )

            with self.db_manager.read_session() as session:
                existing = self.upload_service.find_existing_metadata(
                    session,
                    file_owner=self.file_owner,
                    swim_record_date=file_meta.swim_record_date,
                    file_type=file_meta.file_type,
                )

                if existing:
                    if existing.parse_status in {ParseStatusEnum.PARSED, ParseStatusEnum.CONFIRMED}:
                        self.logger.warning(
                            "Remote file already exists and is parsed: %s", remote_file.remote_path
                        )
                        return CloudSyncResult(
                            remote_file=remote_file,
                            status="duplicate",
                            duplicate=True,
                            message="Remote file already parsed"
                        )
                    if existing.file_hash == file_meta.file_hash:
                        self.logger.warning(
                            "Remote file already exists and is identical: %s", remote_file.remote_path
                        )
                        return CloudSyncResult(
                            remote_file=remote_file,
                            status="duplicate",
                            duplicate=True,
                            message="Remote file already synchronized"
                        )

                storage_path, safe_name = self.upload_service.save_uploaded_file(
                    content,
                    file_meta,
                    self.file_owner,
                )

                self.logger.info("Finished to download remote file %s; stored as %s", remote_file.remote_path, storage_path)
                return CloudSyncResult(
                    remote_file=remote_file,
                    status="synced",
                    message="Downloaded remote file successfully",
                    file_meta=BatchUpsertMetadata(
                        file_name=safe_name,
                        file_path=storage_path,
                        file_owner=self.file_owner,
                        file_meta=file_meta,
                        file_id=existing.file_id if existing else None,
                    ),
                    duplicate=False,
                )
        except RawFileNotSupportedError as exc:
            self.logger.warning("Unsupported file format for %s: %s", remote_file.remote_path, exc)
            return CloudSyncResult(
                remote_file=remote_file,
                status="skipped",
                message=str(exc),
            )
        except RawFileInvalidError as exc:
            self.logger.warning("Invalid file format for %s: %s", remote_file.remote_path, exc)
            return CloudSyncResult(
                remote_file=remote_file,
                status="skipped",
                message=str(exc),
            )

    def _is_supported_file(self, filename: str) -> bool:
        return check_raw_file(filename)
