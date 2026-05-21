"""
FastAPI dependency injection — JWT auth + DB manager lifecycle
"""
import os
import logging
from fastapi import Header, HTTPException, status
from ..utils.jwt_token import verify_token
from ..db.engine import get_db_manager, DatabaseManager

logger = logging.getLogger(__name__)

# ── JWT auth ──────────────────────────────────────────────────────────────────


async def get_current_user(authorization: str = Header(None)) -> str:
    """Extract and verify JWT from ``Authorization: Bearer <token>``.

    Returns:
        The ``sub`` claim (user identifier).

    Raises:
        HTTPException 401 if token is missing, malformed, or invalid.
    """
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization header",
        )
    try:
        scheme, token = authorization.strip().split(maxsplit=1)
        if scheme.lower() != "bearer":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authorization scheme must be Bearer",
            )
        payload = verify_token(token)
        return payload.get("sub", "unknown")
    except HTTPException:
        raise
    except Exception as e:
        logger.warning("JWT verification failed: %s", e)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )


# ── Database ──────────────────────────────────────────────────────────────────


def get_db() -> DatabaseManager:
    """Return the global DatabaseManager singleton.

    Initialises it on first call if not already created.
    Works with FastAPI's ``Depends`` — no need for per-request lifecycle
    since SQLAlchemy sessions are short-lived (context manager).
    """
    manager = get_db_manager(
        config_path=os.getenv("DB_CONFIG_FILE", "conf/db.yaml"),
        environment=os.getenv("DB_ENVIRONMENT", "development"),
    )
    return manager
