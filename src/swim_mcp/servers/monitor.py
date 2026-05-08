"""
servers/monitor.py

Standalone MCP server for application monitoring and log inspection.

This server is independent from domain-specific servers (e.g. swim_coach)
and provides cross-cutting tools for ops and debugging.
"""

from fastmcp import FastMCP
from fastmcp.server.providers import FileSystemProvider
from pathlib import Path

swim_mcp_dir = Path(__file__).parent.parent

name = "app_monitor"
monitor = FastMCP(
    name,
    providers=[FileSystemProvider(swim_mcp_dir / "handlers/monitor")],
)

from starlette.responses import JSONResponse


@monitor.custom_route("/health", methods=["GET"])
async def health_check(request):
    return JSONResponse({"status": "healthy", "service": name})
