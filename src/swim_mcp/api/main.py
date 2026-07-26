"""
FastAPI application — raw file upload API

Provides authenticated endpoints for uploading swim watch FIT/JSON files.
Shares the same JWT auth and database lifecycle as the coaching MCP server.

Run with::

    uvicorn swim_mcp.api.main:app --host 0.0.0.0 --port 8000

..  or via the project's Makefile (if configured).
"""
import os
from dotenv import load_dotenv

load_dotenv()

from datetime import datetime
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile, status
from pydantic import BaseModel

from ..db.engine import DatabaseManager
from ..utils.logger import generate_error_id, setup_logger
from .deps import get_current_user, get_db
from ..services.api.raw_file_service import RawFileUploadService
from ..services.raw_parser import get_raw_file_parser, RawFileNotSupportedError, RawFileInvalidError
from ..services.api.raw_session_service import RawSessionUploadService
from ..services.file_confirm_service import FileConfirmService
from ..utils.pagination import create_page_token, validate_and_extract_page_token

logger = setup_logger(__name__)

# ── Application config ────────────────────────────────────────────────────────
_root_dir = os.getenv("ROOT_DIR", str(Path(__file__).parent.parent.parent.parent))
RAW_FILE_LAYER_DIR = os.getenv(
    "RAW_FILE_LAYER_DIR",
    str(Path(_root_dir) / "data" / "raw_files"),
)
ALLOWED_EXTENSIONS = {".fit", ".json"}
MAX_FILE_SIZE_MB = int(os.getenv("RAW_FILE_MAX_FILE_SIZE_MB", 10))

# ── FastAPI app ───────────────────────────────────────────────────────────────

description = """
Swim data file upload API.

Supports FIT and JSON files exported from swim watches.
All endpoints require JWT authentication via ``Authorization: Bearer <token>``.
"""

app = FastAPI(
    title="Swim File Ingest API",
    version="0.1.0",
    description=description,
)

class SwimSessionInput(BaseModel):
    record_date: datetime
    swimming_style: str
    medley_style: str | None = None
    training_type: str | None = None
    training_plan: str | None = None
    duration: str
    distance: int
    pool_length: str
    average_pace: str
    stroke_rate: int | None = None
    stroke_distance: int | None = None
    stroke_count: int | None = None
    calorie_burnt: int
    average_heart_rate: int
    max_heart_rate: int
    min_heart_rate: int
    swolf: int | None = None
    heart_rate_zone_distribution: str
    moving_time: str | None = None
    rest_time: str | None = None
    tss: int
    epoc: int
    pte: float
    temperature: int
    personal_feeling: str | None = None
    remark: str | None = None
    anomaly_flags: list[str] | None = None

# ── Health ────────────────────────────────────────────────────────────────────


@app.get("/health")
async def health():
    return {"status": "healthy", "service": "swim-file-ingest"}


# ── File upload ───────────────────────────────────────────────────────────────


@app.post("/api/v1/files/upload")
async def upload_file(
    file: UploadFile = File(..., description="FIT 或 JSON 文件"),
    file_owner: str = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db),
):
    """上传原始游泳手表数据文件（FIT / JSON）。

    流程：
    1. 校验文件类型（仅 .fit / .json）
    2. 计算 SHA256 哈希 → 去重检查
    3. 存储到 ``raw_file_layer/{yyyy}/``
    4. 写入 ``raw_data_file_metadata`` 表
    5. 返回文件元数据

    Args:
        file: 上传的文件（multipart form-data）。
        file_owner: 从 JWT token 提取的认证用户（自动注入）。

    Returns:
        包含文件 ID、哈希、存储路径的元数据。
    """
    filename = file.filename or "unknown"

    # ── 1 & 2. 校验并读取文件内容 + 计算哈希 ─────────────────────────────────────
    try:
        parser = get_raw_file_parser(filename)
        content = await file.read()
    except RawFileNotSupportedError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        eid = generate_error_id()
        logger.exception("[%s] Failed to read uploaded file '%s'", eid, filename)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"读取文件失败 [{eid}]",
        )

    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="上传的文件为空。",
        )

    if len(content) > MAX_FILE_SIZE_MB * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"文件大小超过 {MAX_FILE_SIZE_MB} MB 限制。",
        )

    try:
        file_meta = parser.get_file_metadata_from_content(content)
    except (RawFileNotSupportedError, RawFileInvalidError) as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        eid = generate_error_id()
        logger.exception("[%s] Failed to parse file metadata: %s", eid, filename)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"解析文件元数据失败 [{eid}]",
        )

    if not getattr(file_meta, "swim_record_date", None):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="无法提取文件记录日期，无法进行上传去重检查。",
        )

    upload_service = RawFileUploadService(RAW_FILE_LAYER_DIR)

    with db.write_session() as session:
        existing = upload_service.find_existing_metadata(
            session,
            file_owner=file_owner,
            swim_record_date=file_meta.swim_record_date,
            file_type=file_meta.file_type,
        )

        if existing and existing.file_hash == file_meta.file_hash:
            logger.warning(
                "Duplicate upload detected by owner/date/hash: owner=%s date=%s hash=%s existing_file_id=%s",
                file_owner,
                file_meta.swim_record_date,
                file_meta.file_hash[:16],
                existing.file_id,
            )
            return {
                "success": True,
                "duplicate": True,
                "file_id": existing.file_id,
                "file_name": existing.file_name,
                "file_hash": existing.file_hash,
                "file_size": existing.file_size,
            }

        try:
            storage_path, safe_name = upload_service.save_uploaded_file(
                content,
                file_meta,
                file_owner,
            )
        except Exception as e:
            eid = generate_error_id()
            logger.exception("[%s] Failed to save uploaded file '%s'", eid, filename)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"保存文件失败 [{eid}]",
            )

        record = upload_service.upsert_file_metadata(
            session,
            file_meta=file_meta,
            file_owner=file_owner,
            storage_path=storage_path,
            file_name=safe_name,
            existing=existing
        )

        file_id = record.file_id

    return {
        "success": True,
        "duplicate": False,
        "file_id": file_id,
        "file_name": safe_name,
        "file_hash": file_meta.file_hash,
        "file_size": file_meta.file_size,
    }


@app.post("/api/v1/data/upload")
async def upload_raw_sessions(
    swim_sessions: list[SwimSessionInput],
    file_owner: str = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db),
):
    """Upload raw swim session records.

    This endpoint mirrors the MCP `record_swim_session` tool behavior so
    clients can switch from MCP tool calls to direct REST uploads.

    Args:
        swim_sessions: 泳会记录列表。
    """
    if not swim_sessions:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="上传的数据不能为空。",
        )

    upload_service = RawSessionUploadService(db)
    try:
        logger.info("Uploading %d raw swim sessions through API", len(swim_sessions))
        result = upload_service.upload_raw_sessions(
            [session.model_dump() for session in swim_sessions],
            chunk_size=1000,
        )
        logger.info(
            "Raw swim session upload finished: success=%s processed=%d skipped=%d",
            result.success,
            result.processed,
            result.skipped,
        )
    except Exception as e:
        eid = generate_error_id()
        logger.exception("[%s] Raw session upload failed by %s", eid, file_owner)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"数据上传失败 [{eid}]",
        )

    return {
        "success": result.success,
        "message": result.message,
        "processed": result.processed,
        "skipped": result.skipped,
        "failed": result.failed,
    }


@app.get("/api/v1/drafts/pending")
async def api_get_pending_drafts(
    start_date: str | None = None,
    end_date: str | None = None,
    page_size: int = 10,
    page_token: str | None = None,
    file_owner: str = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db),
):
    """获取待确认草稿列表（与 MCP 工具 `get_pending_drafts` 等价的 HTTP 接口）。

    Query params:
        - start_date: YYYY-MM-DD
        - end_date: YYYY-MM-DD
        - page_size: 每页大小，最大 10
        - page_token: 分页令牌
    """
    if page_size > 10 or page_size < 1:
        page_size = 10

    query_params = {"start_date": start_date, "end_date": end_date}
    offset = 0
    try:
        if page_token:
            is_valid, extracted_offset, _ = validate_and_extract_page_token(page_token, query_params)
            if not is_valid:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="分页令牌无效或已过期，请重新查询")
            offset = extracted_offset

        confirm_service = FileConfirmService(db)
        drafts, has_more = confirm_service.get_pending_draft_sessions(
            start_date=start_date,
            end_date=end_date,
            limit=page_size,
            offset=offset,
        )

        result = {"drafts": drafts, "has_more": has_more}
        if has_more:
            result["next_page_token"] = create_page_token(query_params, offset + page_size, page_size)

        return {"success": True, "data": result}
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception:
        eid = generate_error_id()
        logger.exception("[%s] get_pending_drafts API failed by %s", eid, file_owner)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"查询失败 [{eid}]")


@app.post("/api/v1/drafts/confirm")
async def api_confirm_drafts_batch(
    confirmations: list[dict],
    file_owner: str = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db),
):
    """批量确认/更新/删除草稿（与 MCP 工具 `confirm_drafts_batch` 等价）。

    Body: list of confirmation dicts as described in MCP tool.
    """
    if not confirmations:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="confirmations 不能为空")

    confirm_service = FileConfirmService(db)
    try:
        result = confirm_service.batch_confirm_drafts(confirmations)
    except Exception:
        eid = generate_error_id()
        logger.exception("[%s] confirm_drafts_batch API failed by %s", eid, file_owner)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"批量确认失败 [{eid}]")

    return {"success": True, "data": result}
