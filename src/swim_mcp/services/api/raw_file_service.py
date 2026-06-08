import re
import hashlib
from pathlib import Path
from typing import Optional
from sqlalchemy import select
from dataclasses import dataclass
from datetime import datetime

from ...db.enums import ParseStatusEnum
from ...db.models import RawDataFileMetadata
from ...db.utils import get_upsert_stmt
from ...services.raw_parser import RawFileMetadata
from ...utils.logger import setup_logger

logger = setup_logger(__name__)


# data schemas
@dataclass
class BatchUpsertMetadata:
    file_name: str
    file_path: str
    file_owner: str
    file_meta: RawFileMetadata
    file_id: int = None
    parse_status: Optional[str] = ParseStatusEnum.PENDING


@dataclass
class BatchUpsertResult:
    expected_total: int
    processed: int
    skipped: int


class RawFileUploadService:
    """Manage raw file storage and metadata operations."""

    def __init__(self, raw_file_layer_dir: str):
        self.raw_file_layer_dir = Path(raw_file_layer_dir)

    def _sanitize_owner(self, file_owner: str) -> str:
        """Convert the file owner into a safe, unique directory name using a hash.

        Args:
            file_owner: The original file owner string.

        Returns:
            A hashed string representing the owner, suitable for use as a directory name.
        """
        if not file_owner:
            return "unknown"
        
        # Generate a SHA256 hash of the file_owner
        hash_object = hashlib.sha256(file_owner.encode('utf-8'))
        # Use the first 16 characters of the hex digest for a shorter directory name
        hashed_owner = hash_object.hexdigest()[:16]
        
        return hashed_owner

    def build_storage_path(self, file_meta: RawFileMetadata, file_owner: str) -> tuple[Path, Path, str]:
        """Build the destination directory and storage path for an uploaded file."""
        if not file_meta.swim_record_date:
            raise ValueError("Missing swim_record_date in file metadata")

        year_dir = file_meta.swim_record_date.strftime("%Y")
        owner_dir = self._sanitize_owner(file_owner)
        file_name = f"{file_meta.swim_record_date.strftime('%Y-%m-%dT%H%M%S')}.{file_meta.file_type.lower()}"
        dest_dir = self.raw_file_layer_dir / year_dir / owner_dir
        dest_path = dest_dir / file_name
        storage_path = f"{year_dir}/{owner_dir}/{file_name}"
        return dest_dir, dest_path, storage_path

    def save_uploaded_file(self, content: bytes, file_meta: RawFileMetadata, file_owner: str) -> tuple[str, str]:
        """Save the uploaded content to the raw file layer and return storage info."""
        dest_dir, dest_path, storage_path = self.build_storage_path(file_meta, file_owner)
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_path.write_bytes(content)
        logger.info(
            "Stored raw file to %s (owner=%s, size=%d, hash=%s)",
            storage_path,
            file_owner,
            len(content),
            file_meta.file_hash[:16],
        )
        return storage_path, dest_path.name

    def find_existing_metadata(self, session, file_owner: str, swim_record_date, file_type: str):
        """Find existing metadata using stable keys: owner + swim_record_date + file_type."""
        stmt = select(RawDataFileMetadata).where(
            RawDataFileMetadata.file_owner == file_owner,
            RawDataFileMetadata.swim_record_date == swim_record_date,
            RawDataFileMetadata.file_type == file_type,
        ).order_by(RawDataFileMetadata.updated_at.desc())
        return session.execute(stmt).scalar_one_or_none()

    def upsert_file_metadata(
        self,
        session,
        file_meta: RawFileMetadata,
        file_owner: str,
        storage_path: str,
        file_name: str,
        existing: Optional[RawDataFileMetadata] = None
    ) -> RawDataFileMetadata:
        """Create or update the raw file metadata entry."""
        existing = existing if existing is not None else self.find_existing_metadata(
                session,
                file_owner=file_owner,
                swim_record_date=file_meta.swim_record_date,
                file_type=file_meta.file_type,
            )
        if existing:
            if existing.parse_status in {ParseStatusEnum.PARSED, ParseStatusEnum.CONFIRMED}:
                logger.warning(
                    "Skipping upload for owner/date/status: owner=%s date=%s status=%s existing_file_id=%s",
                    file_owner,
                    file_meta.swim_record_date,
                    file_meta.parse_status,
                    existing.file_id,
                )
                return existing
            if existing.file_hash == file_meta.file_hash:
                logger.warning(
                    "Duplicate file detected by owner/date: owner=%s date=%s hash=%s",
                    file_owner,
                    file_meta.swim_record_date,
                    file_meta.file_hash[:16],
                )
                return existing

            logger.info(
                "Updating existing raw metadata record %s for owner=%s date=%s",
                existing.file_id,
                file_owner,
                file_meta.swim_record_date,
            )
            existing.file_name = file_name
            existing.file_path = storage_path
            existing.file_hash = file_meta.file_hash
            existing.file_size = file_meta.file_size
            existing.original_file_name = file_meta.original_file_name
            existing.device_name = file_meta.device_name
            existing.device_serial_number = file_meta.device_serial_number
            existing.device_manufacturer = file_meta.device_manufacturer
            existing.device_product_name = file_meta.device_product_name
            existing.device_product = file_meta.device_product
            existing.swim_record_date = file_meta.swim_record_date
            existing.parse_status = ParseStatusEnum.PENDING
            session.add(existing)
            session.flush()
            return existing

        logger.info(
            "Creating raw metadata record for owner=%s date=%s hash=%s",
            file_owner,
            file_meta.swim_record_date,
            file_meta.file_hash[:16],
        )
        record = RawDataFileMetadata(
            file_name=file_name,
            file_path=storage_path,
            file_owner=file_owner,
            original_file_name=file_meta.original_file_name,
            file_type=file_meta.file_type,
            file_hash=file_meta.file_hash,
            file_size=file_meta.file_size,
            device_name=file_meta.device_name,
            device_serial_number=file_meta.device_serial_number,
            device_manufacturer=file_meta.device_manufacturer,
            device_product_name=file_meta.device_product_name,
            device_product=file_meta.device_product,
            swim_record_date=file_meta.swim_record_date,
            parse_status=ParseStatusEnum.PENDING,
        )
        session.add(record)
        session.flush()
        return record
    
    def batch_upsert_metadata(self, session, 
                              upsert_metas: list[BatchUpsertMetadata]) -> BatchUpsertResult:
        """Batch upsert metadata records. This is more efficient for large batches of files."""
        result = BatchUpsertResult(
            expected_total=len(upsert_metas),
            processed=0,
            skipped=0
        )
        new_metas = []
        exists_metas = []
        for meta in upsert_metas:
            if meta.file_id is None:
                new_metas.append(self.get_new_metadata_from_file_meta(
                    file_meta=meta.file_meta,
                    file_owner=meta.file_owner,
                    storage_path=meta.file_path,
                    file_name=meta.file_name
                ))
            else:
                exists_metas.append(self.get_update_metadata_from_file_meta(
                    file_id=meta.file_id,
                    file_meta=meta.file_meta,
                    file_owner=meta.file_owner,
                    storage_path=meta.file_path,
                    file_name=meta.file_name,
                    parse_status=meta.parse_status
                ))
        if new_metas:
            stmt = get_upsert_stmt(session, new_metas, RawDataFileMetadata)
            cursor_result = session.execute(stmt)
            result.processed += cursor_result.rowcount
        
        if exists_metas:
            update_columns = [
                "file_name",
                "file_path",
                "file_hash",
                "file_size",
                "original_file_name",
                "device_name",
                "device_serial_number",
                "device_manufacturer",
                "device_product_name",
                "device_product",
                "swim_record_date",
                "parse_status",
                "updated_at"
            ]
            stmt = get_upsert_stmt(session,exists_metas,
                                   RawDataFileMetadata,
                                   ["file_id"],
                                   'do_update',
                                   update_columns)
            cursor_result = session.execute(stmt)
            result.processed += cursor_result.rowcount

        result.skipped = result.expected_total - result.processed 
        return result
    
    def get_new_metadata_from_file_meta(self, 
                                        file_meta: RawFileMetadata, 
                                        file_owner: str,
                                        storage_path: str, 
                                        file_name: str) -> dict:
        """Helper to create a NewRawDataFileMetadata from file metadata and storage info."""
        return {
            "file_name": file_name,
            "file_path": storage_path,
            "file_owner": file_owner,
            "original_file_name": file_meta.original_file_name,
            "file_type": file_meta.file_type,
            "file_hash": file_meta.file_hash,
            "file_size": file_meta.file_size,
            "device_name": file_meta.device_name,
            "device_serial_number": file_meta.device_serial_number,
            "device_manufacturer": file_meta.device_manufacturer,
            "device_product_name": file_meta.device_product_name,
            "device_product": file_meta.device_product,
            "swim_record_date": file_meta.swim_record_date,
        }
    
    def get_update_metadata_from_file_meta(self, file_id: int,
                                        file_meta: RawFileMetadata, 
                                        file_owner: str,
                                        storage_path: str, 
                                        file_name: str,
                                        parse_status: Optional[str] = ParseStatusEnum.PENDING) -> dict:
        """Helper to create an ExistsRawDataFileMetadata from existing record and new file metadata."""
        return {
            "file_id": file_id,
            "file_name": file_name,
            "file_path": storage_path,
            "file_owner": file_owner,
            "original_file_name": file_meta.original_file_name,
            "file_type": file_meta.file_type,
            "file_hash": file_meta.file_hash,
            "file_size": file_meta.file_size,
            "device_name": file_meta.device_name,
            "device_serial_number": file_meta.device_serial_number,
            "device_manufacturer": file_meta.device_manufacturer,
            "device_product_name": file_meta.device_product_name,
            "device_product": file_meta.device_product,
            "swim_record_date": file_meta.swim_record_date,
            "parse_status": parse_status,
            "updated_at": datetime.now()
        }
