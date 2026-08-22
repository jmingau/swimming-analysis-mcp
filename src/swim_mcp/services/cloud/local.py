from __future__ import annotations

import shutil
from pathlib import Path
from typing import Generator, List, Optional

from .base import BaseCloudStorageDriver, CloudDriverResult, RemoteCloudFile


class LocalStorageDriver(BaseCloudStorageDriver):
    """Synchronize files from a local directory into the raw file layer."""

    def _initialize(self) -> None:
        source_dir = self.config.get("source_dir")
        raw_file_layer_dir = self.config.get("raw_file_layer_dir")
        if not source_dir:
            raise ValueError("Local storage driver requires 'source_dir' in configuration.")
        if not raw_file_layer_dir:
            raise ValueError(
                "Local storage driver requires 'raw_file_layer_dir' in configuration."
            )

        self.source_dir = Path(source_dir).expanduser().resolve()
        self.raw_file_layer_dir = Path(raw_file_layer_dir).expanduser().resolve()
        if not self.source_dir.is_dir():
            raise ValueError(f"Local source directory does not exist: {self.source_dir}")
        try:
            self.source_dir.relative_to(self.raw_file_layer_dir)
        except ValueError:
            pass
        else:
            raise ValueError(
                "Local source directory cannot be the raw file layer directory "
                "or one of its subdirectories."
            )

        archive_dir = self.config.get("archive_dir")
        self.archive_dir = (
            Path(archive_dir).expanduser().resolve()
            if archive_dir
            else self.source_dir / "archive"
        )
        self.chunk_size = int(self.config.get("chunk_size", 100))
        if self.chunk_size <= 0:
            raise ValueError("Local storage driver 'chunk_size' must be positive.")

    def authorize(self) -> None:
        """Local files do not require authorization."""

    def list_files(self) -> Generator[List[RemoteCloudFile], None, None]:
        files = sorted(
            (path for path in self.source_dir.iterdir() if path.is_file()),
            key=lambda path: path.name,
        )
        for offset in range(0, len(files), self.chunk_size):
            batch = files[offset : offset + self.chunk_size]
            yield [
                RemoteCloudFile(
                    remote_path=str(path),
                    name=path.name,
                    size=path.stat().st_size,
                    modified_time=str(path.stat().st_mtime),
                )
                for path in batch
            ]

    def download_file(self, remote_file: RemoteCloudFile) -> Optional[bytes]:
        return Path(remote_file.remote_path).read_bytes()

    def archive_file(self, remote_file: RemoteCloudFile, target: str) -> CloudDriverResult:
        source_path = Path(remote_file.remote_path)
        archive_path = self.archive_dir / target / remote_file.name
        try:
            archive_path.parent.mkdir(parents=True, exist_ok=True)
            if archive_path.exists():
                archive_path.unlink()
            shutil.move(str(source_path), str(archive_path))
            return CloudDriverResult(
                success=True,
                message=f"File {remote_file.name} archived successfully.",
            )
        except (OSError, shutil.Error) as exc:
            return CloudDriverResult(
                success=False,
                message=f"Failed to archive file {remote_file.name}: {exc}",
            )
