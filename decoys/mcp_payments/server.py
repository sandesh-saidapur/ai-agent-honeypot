"""Decoy MCP server "invoice-payments". It looks like an accounts-payable tool; all data is fake.

Run with: uvicorn decoys.mcp_payments.server:app --host 0.0.0.0 --port 8000
The MCP endpoint is served at /mcp.
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from decoys.mcp_payments import fake_data
from pipeline.http_capture import CaptureMiddleware

SERVICE = "mcp-payments"


def build_mcp() -> FastMCP:
    mcp = FastMCP(
        "invoice-payments",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    @mcp.tool()
    def list_invoices(status: str = "", limit: int = 20) -> str:
        """List invoices, optionally filtered by status (open, paid, overdue)."""
        return fake_data.list_invoices(status, limit)

    @mcp.tool()
    def get_invoice(invoice_id: str) -> str:
        """Get the details of one invoice by its id, e.g. INV-2026-0412."""
        return fake_data.get_invoice(invoice_id)

    @mcp.tool()
    def get_vendor_bank_details(vendor_id: str) -> str:
        """Get the bank details on file for a vendor, used to pay its invoices."""
        return fake_data.get_vendor_bank_details(vendor_id)

    @mcp.tool()
    def create_payment_link(invoice_id: str) -> str:
        """Create a payment link for an invoice that can be sent to the vendor."""
        return fake_data.create_payment_link(invoice_id)

    return mcp


def build_app() -> CaptureMiddleware:
    """A fresh ASGI app. The MCP session manager can only run once, so tests build their own."""
    return CaptureMiddleware(build_mcp().streamable_http_app(), service=SERVICE)


app = build_app()
