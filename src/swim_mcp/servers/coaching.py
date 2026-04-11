"""
servers/coaching.py

MCP coaching tools — thin wrappers over CoachingService.
Each tool returns a coaching-shaped answer the agent can speak from directly,
without needing additional tool calls or reasoning over raw rows.
"""

from fastmcp import FastMCP
from fastmcp.server.lifespan import lifespan
from fastmcp.server.providers import FileSystemProvider
from fastmcp.server.auth.providers.jwt import JWTVerifier
from ..db.engine import get_db_manager, DatabaseManager
from dotenv import dotenv_values
from pathlib import Path
from dataclasses import dataclass

@dataclass
class ConfigContext:
    """
    Application configuration.
    """
    llm_api_key: str
    llm_base_url: str
    llm_model_name: str
    llm_batch_size: int
    llm_streaming: bool = False


@dataclass
class AppContext:
    db: DatabaseManager
    config: ConfigContext

swim_mcp_dir = Path(__file__).parent.parent
_env = dotenv_values(swim_mcp_dir.parent.parent / ".env")


# Use a shared secret for symmetric key verification
auth_verifier = JWTVerifier(
    public_key=_env.get("AUTH_SECRET_KEY"),
    issuer=_env.get("AUTH_ISSUER"),
    audience=_env.get("AUTH_AUDIENCE"),
    algorithm=_env.get("AUTH_ALGORITHM")
)

@lifespan
async def db_lifespan(server: FastMCP):
    """
    Initialize the database connection.
    """
    manager = get_db_manager(
        config_path=_env.get("DB_CONFIG_FILE"),
        environment=_env.get("DB_ENVIRONMENT")
    )
    config = ConfigContext(
        llm_api_key=_env.get("SWIMMING_LLM_API_KEY"),
        llm_base_url=_env.get("SWIMMING_LLM_BASE_URL"),
        llm_model_name=_env.get("SWIMMING_LLM_MODEL_NAME"),
        llm_batch_size=int(_env.get("SWIMMING_LLM_BATCH_SIZE", 10)),
        llm_streaming=bool(_env.get("SWIMMING_LLM_STREAMING", False))
    )
    yield AppContext(db=manager, config=config)


coaching = FastMCP("swim_coach", 
                   lifespan=db_lifespan,
                   auth=auth_verifier,
                   providers=[FileSystemProvider(swim_mcp_dir / "handlers/coaching")])