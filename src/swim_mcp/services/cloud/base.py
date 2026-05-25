from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from logging import Logger
from typing import Any


@dataclass
class RemoteCloudFile:
    """Metadata for a remote cloud file."""
    remote_path: str
    name: str
    size: int
    md5: str | None = None
    modified_time: str | None = None


class BaseCloudStorageDriver(ABC):
    """Base interface for cloud storage sync drivers."""

    def __init__(self, config: dict[str, Any], logger: Logger):
        self.config = config or {}
        self.logger = logger

    @abstractmethod
    def authorize(self) -> None:
        """Prepare the cloud driver for authenticated requests."""

    @abstractmethod
    def list_files(self) -> list[RemoteCloudFile]:
        """List files available for sync in the configured remote directory."""

    @abstractmethod
    def download_file(self, remote_path: str) -> bytes:
        """Download a single remote file and return its content."""
