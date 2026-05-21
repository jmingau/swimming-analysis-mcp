import os
from typing import Sequence

from ...db.engine import DatabaseManager
from ...services.elt_service import ELTService
from ...utils.logger import setup_logger

logger = setup_logger(__name__)


def _parse_bool(value: str | bool | None) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


class RawSessionUploadService:
    """Manage raw session upload operations for the API."""

    def __init__(self, db_manager: DatabaseManager):
        self._db_manager = db_manager
        self._llm_api_key = os.getenv("SWIMMING_LLM_API_KEY", "")
        self._llm_base_url = os.getenv("SWIMMING_LLM_BASE_URL", "")
        self._llm_model_name = os.getenv("SWIMMING_LLM_MODEL_NAME", "")
        self._llm_batch_size = int(os.getenv("SWIMMING_LLM_BATCH_SIZE", 10))
        self._llm_streaming = _parse_bool(os.getenv("SWIMMING_LLM_STREAMING", False))

    def upload_raw_sessions(self, raw_rows: Sequence[dict], chunk_size: int = 1000):
        """Upload raw swim sessions using ELTService."""
        if not isinstance(raw_rows, Sequence):
            raise ValueError("raw_rows must be a sequence of session records")

        elt_service = ELTService(
            db_manager=self._db_manager,
            llm_api_key=self._llm_api_key,
            llm_base_url=self._llm_base_url,
            llm_model_name=self._llm_model_name,
            llm_streaming=self._llm_streaming,
            llm_batch_size=self._llm_batch_size,
        )
        logger.info("Uploading %d raw swim sessions through API", len(raw_rows))
        result = elt_service.upload_raw_sessions(list(raw_rows), chunk_size=chunk_size)
        logger.info(
            "Raw swim session upload finished: success=%s processed=%d skipped=%d",
            result.success,
            result.processed,
            result.skipped,
        )
        return result
