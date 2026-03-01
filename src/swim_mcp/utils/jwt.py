# src/swim_mcp/utils/jwt.py
"""
JWT token utilities for MCP server authentication (HMAC/symmetric key).
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import jwt
from dotenv import dotenv_values

_env = dotenv_values(Path(__file__).parent.parent.parent.parent / ".env")


class AuthConfigError(Exception):
    """Raised when required auth environment variables are missing or invalid."""
    pass


def _get_auth_config() -> dict:
    required = ["AUTH_SECRET_KEY", "AUTH_AUDIENCE", "AUTH_ISSUER", "AUTH_ALGORITHM"]
    missing = [k for k in required if not _env.get(k)]
    if missing:
        raise AuthConfigError(
            f"Missing required env vars: {', '.join(missing)}\n"
            "Copy _env.example to .env and fill in the auth settings."
        )
    return {
        "secret_key": _env["AUTH_SECRET_KEY"],
        "audience": _env["AUTH_AUDIENCE"],
        "issuer": _env["AUTH_ISSUER"],
        "algorithm": _env["AUTH_ALGORITHM"],
        "token_expire_days": int(_env.get("AUTH_TOKEN_EXPIRE_DAYS", 7)),
    }


def generate_token(sub: str, exp_days: int | None = None, scope: str = "") -> tuple[str, int]:
    """
    Generate a signed JWT bearer token.

    Returns:
        (token_string, expire_days)
    """
    auth = _get_auth_config()
    expire_days = exp_days if exp_days is not None else auth["token_expire_days"]
    expiration = datetime.now(timezone.utc) + timedelta(days=expire_days)

    payload = {
        "sub": sub,
        "iss": auth["issuer"],
        "aud": auth["audience"],
        "exp": expiration,
        "scope": scope,
    }
    token = jwt.encode(payload, auth["secret_key"], algorithm=auth["algorithm"])
    return token, expire_days


def verify_token(token: str) -> dict:
    """
    Verify and decode a JWT token.

    Raises:
        jwt.ExpiredSignatureError: if the token has expired
        jwt.InvalidTokenError: if the token is invalid
        AuthConfigError: if auth config is missing
    """
    auth = _get_auth_config()
    return jwt.decode(
        token,
        auth["secret_key"],
        algorithms=[auth["algorithm"]],
        audience=auth["audience"],
        issuer=auth["issuer"],
    )