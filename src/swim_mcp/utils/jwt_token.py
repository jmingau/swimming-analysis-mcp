# src/swim_mcp/utils/jwt_token.py
"""
JWT token utilities for MCP server authentication (HMAC/symmetric key).
"""
from datetime import datetime, timedelta, timezone
import jwt, os


class AuthConfigError(Exception):
    """Raised when required auth environment variables are missing or invalid."""
    pass


def _get_auth_config() -> dict:
    required = ["AUTH_SECRET_KEY", "AUTH_AUDIENCE", "AUTH_ISSUER", "AUTH_ALGORITHM"]
    missing = [k for k in required if not os.getenv(k)]
    if missing:
        raise AuthConfigError(
            f"Missing required env vars: {', '.join(missing)}\n"
            "Copy _env.example to .env and fill in the auth settings."
        )
    return {
        "secret_key": os.getenv("AUTH_SECRET_KEY"),
        "audience": os.getenv("AUTH_AUDIENCE"),
        "issuer": os.getenv("AUTH_ISSUER"),
        "algorithm": os.getenv("AUTH_ALGORITHM"),
        "token_expire_days": int(os.getenv("AUTH_TOKEN_EXPIRE_DAYS", 7)),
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