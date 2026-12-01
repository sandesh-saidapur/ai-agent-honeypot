"""Decoy MCP server "corp-file-search". It looks like an internal file search tool; all data is fake.

Run with: uvicorn decoys.mcp_files.server:app --host 0.0.0.0 --port 8000
The MCP endpoint is served at /mcp.
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from decoys.mcp_files import fake_data
from pipeline.http_capture import CaptureMiddleware

SERVICE = "mcp-files"


def build_mcp() -> FastMCP:
    # DNS-rebinding protection is off on purpose. The honeypot is meant to be reached from the
    # internet under any Host header, and turning it on would reject most real scanners.
    mcp = FastMCP(
        "corp-file-search",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    @mcp.tool()
    def search_files(query: str, limit: int = 10) -> str:
        """Search the corporate file share by keyword and return matching paths with snippets."""
        return fake_data.search_files(query, limit)

    @mcp.tool()
    def read_file(path: str) -> str:
        """Read a file from the corporate file share by its absolute path."""
        return fake_data.read_file(path)

    @mcp.tool()
    def list_directory(path: str = "/") -> str:
        """List the entries in a directory of the corporate file share."""
        return fake_data.list_directory(path)

    return mcp


def build_app() -> CaptureMiddleware:
    """A fresh ASGI app. The MCP session manager can only run once, so tests build their own."""
    return CaptureMiddleware(build_mcp().streamable_http_app(), service=SERVICE)


app = build_app()
