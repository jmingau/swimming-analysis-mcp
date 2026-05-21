"""
FastAPI application — raw file upload API

Provides authenticated endpoints for uploading swim watch FIT/JSON files.
Shares the same JWT auth and database lifecycle as the coaching MCP server.

Run with::

    uvicorn swim_mcp.api.main:app --host 0.0.0.0 --port 8000

..  or via the project's Makefile (if configured).
"""
import os
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile, status

from ..db.engine import DatabaseManager
from ..utils.logger import generate_error_id, setup_logger
from .deps import get_current_user, get_db
from ..services.raw_parser import get_raw_file_parser, RawFileNotSupportedError, RawFileInvalidError
from dotenv import load_dotenv

load_dotenv()
logger = setup_logger(__name__)

# ── Application config ────────────────────────────────────────────────────────

_root_dir = os.getenv("ROOT_DIR", str(Path.cwd()))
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
    # ── 3. 去重检查 ─────────────────────────────────────────────────────
    from ..db.models import RawDataFileMetadata
    from sqlalchemy import select

    with db.write_session() as session:
        existing = session.execute(
            select(RawDataFileMetadata).where(
                RawDataFileMetadata.file_hash == file_meta.file_hash
            )
        ).scalar_one_or_none()

        if existing:
            logger.info(
                "Duplicate upload detected: hash=%s, existing file_id=%d",
                file_meta.file_hash[:16], existing.file_id,
            )
            return {
                "success": True,
                "duplicate": True,
                "file_id": existing.file_id,
                "file_name": existing.file_name,
                "file_hash": existing.file_hash,
                "file_size": existing.file_size,
                "storage_path": existing.file_path,
            }

        # ── 4. 存储文件 ──────────────────────────────────────────────────
        # 目录结构：raw_file_layer/{yyyy}/{filename}
        year_dir = file_meta.swim_record_date.strftime("%Y")
        dest_dir = Path(RAW_FILE_LAYER_DIR) / year_dir
        dest_dir.mkdir(parents=True, exist_ok=True)

        # 避免同名覆盖：在哈希前缀插入文件名
        safe_name = f"{file_meta.swim_record_date.strftime("%Y-%m-%dT%H%M%S")}_{file_owner}.{file_meta.file_type.lower()}"
        dest_path = dest_dir / safe_name
        dest_path.write_bytes(content)

        storage_path = f"{year_dir}/{safe_name}"
        logger.info("File stored: %s (%d bytes, hash=%s)", storage_path, 
                    file_meta.file_size, 
                    file_meta.file_hash[:16])

        # ── 5. 写入元数据表 ──────────────────────────────────────────────
        record = RawDataFileMetadata(
            file_name=safe_name,
            file_path=storage_path,
            file_owner=file_owner,
            **file_meta.to_dict(),
        )
        session.add(record)
        session.flush()  # 获取 file_id
        new_id = record.file_id

    return {
        "success": True,
        "duplicate": False,
        "file_id": new_id,
        "file_name": safe_name,
        "file_hash": file_meta.file_hash,
        "file_size": file_meta.file_size,
        "storage_path": storage_path,
    }
