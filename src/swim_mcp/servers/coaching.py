"""
servers/coaching.py

MCP coaching tools — thin wrappers over CoachingService.
Each tool returns a coaching-shaped answer the agent can speak from directly,
without needing additional tool calls or reasoning over raw rows.
"""
from dotenv import load_dotenv

load_dotenv()

from fastmcp import FastMCP
from fastmcp.server.lifespan import lifespan
from fastmcp.server.providers import FileSystemProvider
from fastmcp.server.auth.providers.jwt import JWTVerifier
from ..db.engine import get_db_manager, DatabaseManager
from pathlib import Path
from dataclasses import dataclass
import os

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

# Use a shared secret for symmetric key verification
auth_verifier = JWTVerifier(
    public_key=os.getenv("AUTH_SECRET_KEY"),
    issuer=os.getenv("AUTH_ISSUER"),
    audience=os.getenv("AUTH_AUDIENCE"),
    algorithm=os.getenv("AUTH_ALGORITHM")
)

@lifespan
async def db_lifespan(server: FastMCP):
    """
    Initialize the database connection.
    """
    manager = get_db_manager(
        config_path=os.getenv("DB_CONFIG_FILE"),
        environment=os.getenv("DB_ENVIRONMENT")
    )
    config = ConfigContext(
        llm_api_key=os.getenv("SWIMMING_LLM_API_KEY"),
        llm_base_url=os.getenv("SWIMMING_LLM_BASE_URL"),
        llm_model_name=os.getenv("SWIMMING_LLM_MODEL_NAME"),
        llm_batch_size=int(os.getenv("SWIMMING_LLM_BATCH_SIZE", 10)),
        llm_streaming=bool(os.getenv("SWIMMING_LLM_STREAMING", False))
    )
    yield AppContext(db=manager, config=config)


name = "swim_coach"
coaching = FastMCP(name, 
                   lifespan=db_lifespan,
                   auth=auth_verifier,
                   providers=[FileSystemProvider(swim_mcp_dir / "handlers/coaching")])

from starlette.responses import JSONResponse

@coaching.custom_route("/health", methods=["GET"])
async def health_check(request):
    return JSONResponse({"status": "healthy", "service": name})