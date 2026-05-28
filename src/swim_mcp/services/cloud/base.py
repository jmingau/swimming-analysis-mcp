from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from logging import Logger
from typing import Any, Generator, List, Optional


# ----------
# schemas
# ----------
@dataclass
class MappingColumn:
    key: str
    required: bool = False
    default: Optional[Any] = None


@dataclass
class CloudDriverResult:
    success: bool
    message: str
    details: Any = None


@dataclass
class RemoteCloudFile:
    """Metadata for a remote cloud file."""
    remote_path: str
    name: str
    size: int
    md5: str | None = None
    modified_time: str | None = None
    fs_id: int | None = None


class CloudStorageError(Exception):
    """Base exception for cloud storage errors."""
    pass


class BaseCloudStorageDriver(ABC):
    """Base interface for cloud storage sync drivers."""

    def __init__(self, config: dict[str, Any], logger: Logger):
        self.config = config or {}
        self.logger = logger
        self._initialize()

    def _initialize(self) -> None:
        """Perform any necessary initialization steps for the driver."""
        pass

    @abstractmethod
    def authorize(self) -> None:
        """Prepare the cloud driver for authenticated requests."""

    @abstractmethod
    def list_files(self) -> Generator[List[RemoteCloudFile], None, None]:
        """List files available for sync in the configured remote directory."""

    @abstractmethod
    def download_file(self, remote_file: RemoteCloudFile) -> Optional[bytes]:
        """Download a single remote file and return its content."""

    @abstractmethod
    def archive_file(self, remote_file: RemoteCloudFile, target: str) -> CloudDriverResult:
        """Optionally archive or delete the remote file after successful processing."""
