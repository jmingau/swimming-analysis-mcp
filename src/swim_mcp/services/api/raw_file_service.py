import re
from pathlib import Path
from sqlalchemy import select

from ...db.enums import ParseStatusEnum
from ...db.models import RawDataFileMetadata
from ...services.raw_parser import RawFileMetadata
from ...utils.logger import setup_logger

logger = setup_logger(__name__)


class RawFileUploadService:
    """Manage raw file storage and metadata operations."""

    def __init__(self, raw_file_layer_dir: str):
        self.raw_file_layer_dir = Path(raw_file_layer_dir)

    def _sanitize_owner(self, file_owner: str) -> str:
        """Convert the file owner into a safe directory name.

        Only replace characters that are unsafe in filesystem names.
        Chinese and other unicode characters are preserved.
        """
        if not file_owner:
            return "unknown"
        sanitized = re.sub(r"[\\/:\*\?\"<>\|\x00-\x1f]", "_", file_owner)
        return sanitized.strip(" \t\n\r\f\v") or "unknown"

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
    ) -> RawDataFileMetadata:
        """Create or update the raw file metadata entry."""
        existing = self.find_existing_metadata(
            session,
            file_owner=file_owner,
            swim_record_date=file_meta.swim_record_date,
            file_type=file_meta.file_type,
        )

        if existing:
            if existing.file_hash == file_meta.file_hash:
                logger.info(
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
