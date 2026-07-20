"""
servers/monitor.py

Standalone MCP server for application monitoring and log inspection.

This server is independent from domain-specific servers (e.g. swim_coach)
and provides cross-cutting tools for ops and debugging.
"""
from dotenv import load_dotenv

load_dotenv()

from fastmcp import FastMCP
from fastmcp.server.providers import FileSystemProvider
from fastmcp.server.auth.providers.jwt import JWTVerifier
from pathlib import Path
import os

swim_mcp_dir = Path(__file__).parent.parent

# Use a shared secret for symmetric key verification
auth_verifier = JWTVerifier(
    public_key=os.getenv("AUTH_SECRET_KEY"),
    issuer=os.getenv("AUTH_ISSUER"),
    audience=os.getenv("AUTH_AUDIENCE"),
    algorithm=os.getenv("AUTH_ALGORITHM")
)

name = "swim_mcp_monitor"
monitor = FastMCP(
    name,
    auth=auth_verifier,
    providers=[FileSystemProvider(swim_mcp_dir / "handlers/monitor")],
)

from starlette.responses import JSONResponse


@monitor.custom_route("/health", methods=["GET"])
async def health_check(request):
    return JSONResponse({"status": "healthy", "service": name})
