import logging
from decimal import Decimal
from typing import Any, Dict, List, Optional
from mcp.server.fastmcp import FastMCP

from mandatemcp.config import settings
from mandatemcp.db import db
from mandatemcp.mandate import issue_mandate
from mandatemcp.audit import audit_logger
from mandatemcp.models import AuditAction, MandateStatus

logger = logging.getLogger("mandatemcp.server")

# Initialize FastMCP Server
mcp_server = FastMCP(
    "MandateMCP",
    instructions="Merchant server exposing catalog discovery and mandate-gated checkout authorization.",
)


@mcp_server.tool()
def list_products() -> List[Dict[str, Any]]:
    """
    List all available merchant products in the catalog.
    No authorization needed (Discovery layer).
    """
    db.seed_products()
    products = db.list_products()
    return [
        {
            "product_id": p.product_id,
            "name": p.name,
            "description": p.description,
            "price": float(p.price),
            "currency": p.currency,
            "stock": p.stock,
        }
        for p in products
    ]


@mcp_server.tool()
def get_price(product_id: str) -> Dict[str, Any]:
    """
    Get current price and stock status for a specific product by product_id.
    """
    db.seed_products()
    product = db.get_product(product_id)
    if not product:
        return {
            "error": f"Product with ID '{product_id}' not found.",
            "found": False,
        }
    return {
        "product_id": product.product_id,
        "name": product.name,
        "description": product.description,
        "price": float(product.price),
        "currency": product.currency,
        "stock": product.stock,
        "found": True,
    }


@mcp_server.tool()
def create_cart(product_ids: List[str]) -> Dict[str, Any]:
    """
    Create a shopping cart session with one or more product IDs.
    Returns cart_id, total amount, and item details.
    """
    db.seed_products()
    if not product_ids:
        return {
            "error": "product_ids list cannot be empty.",
            "success": False,
        }

    try:
        cart = db.create_cart(product_ids)
        return {
            "cart_id": cart.cart_id,
            "product_ids": cart.product_ids,
            "total": float(cart.total),
            "currency": cart.currency,
            "item_count": len(cart.product_ids),
            "success": True,
        }
    except ValueError as e:
        return {
            "error": str(e),
            "success": False,
        }


@mcp_server.tool()
def request_mandate(
    agent_id: str,
    requested_cap: float,
    ttl_seconds: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Request a cryptographically signed spending mandate for an agent.
    If requested_cap <= auto-approve threshold, it is automatically signed and activated.
    Otherwise, it is marked PENDING for merchant review.
    """
    cap_decimal = Decimal(str(requested_cap))
    ttl = ttl_seconds or settings.DEFAULT_MANDATE_TTL
    
    # Audit: mandate requested
    audit_logger.log(
        agent_id=agent_id,
        action=AuditAction.MANDATE_REQUESTED,
        amount=cap_decimal,
        reason=f"Agent requested mandate with spend cap of Rs {cap_decimal:,.2f} and TTL {ttl}s",
    )

    mandate = issue_mandate(
        agent_id=agent_id,
        requested_cap=cap_decimal,
        ttl_seconds=ttl,
        merchant_id=settings.MERCHANT_ID,
        auto_approve_threshold=settings.AUTO_APPROVE_THRESHOLD,
        secret=settings.HMAC_SECRET,
    )
    db.save_mandate(mandate)

    if mandate.status == MandateStatus.ACTIVE:
        audit_logger.log(
            agent_id=agent_id,
            action=AuditAction.MANDATE_GRANTED,
            mandate_id=mandate.mandate_id,
            amount=cap_decimal,
            reason=f"Auto-approved mandate within threshold (<= Rs {settings.AUTO_APPROVE_THRESHOLD:,.2f}). HMAC-SHA256 signature attached.",
        )
        return {
            "mandate_id": mandate.mandate_id,
            "agent_id": mandate.agent_id,
            "merchant_id": mandate.merchant_id,
            "spend_cap": float(mandate.spend_cap),
            "currency": mandate.currency,
            "issued_at": mandate.issued_at.isoformat(),
            "expires_at": mandate.expires_at.isoformat(),
            "status": mandate.status.value,
            "signature": mandate.signature,
            "message": "Mandate active and signed. Ready for gated checkout.",
        }
    else:
        return {
            "mandate_id": mandate.mandate_id,
            "agent_id": mandate.agent_id,
            "merchant_id": mandate.merchant_id,
            "spend_cap": float(mandate.spend_cap),
            "currency": mandate.currency,
            "issued_at": mandate.issued_at.isoformat(),
            "expires_at": mandate.expires_at.isoformat(),
            "status": mandate.status.value,
            "signature": "",
            "message": f"Requested cap Rs {cap_decimal:,.2f} exceeds auto-approve threshold Rs {settings.AUTO_APPROVE_THRESHOLD:,.2f}. Status is PENDING merchant approval.",
        }


@mcp_server.tool()
def get_audit_log(
    limit: int = 50,
    action: Optional[str] = None,
    agent_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Retrieve append-only audit trail logs.
    """
    entries = audit_logger.query(limit=limit, action=action, agent_id=agent_id)
    return [
        {
            "entry_id": e.entry_id,
            "timestamp": e.timestamp.isoformat(),
            "agent_id": e.agent_id,
            "mandate_id": e.mandate_id,
            "action": e.action.value,
            "amount": float(e.amount) if e.amount is not None else None,
            "reason": e.reason,
        }
        for e in entries
    ]


def run_server():
    """Run the MCP server over stdio."""
    mcp_server.run()


if __name__ == "__main__":
    run_server()
