import logging
from decimal import Decimal
from typing import Any, Dict, List, Optional
from mcp.server.fastmcp import FastMCP

from mandatemcp.config import settings
from mandatemcp.db import db
from mandatemcp.mandate import issue_mandate, sign_mandate, validate_mandate, explain_mandate
from mandatemcp.audit import audit_logger
from mandatemcp.models import AuditAction, MandateStatus
from mandatemcp.razorpay_client import razorpay_client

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
def approve_mandate(
    mandate_id: str,
    approver_role: str = "merchant_admin",
) -> Dict[str, Any]:
    """
    Merchant approval action for pending mandates exceeding the auto-approve threshold.
    Signs the mandate and transitions status from PENDING to ACTIVE.
    """
    mandate = db.get_mandate(mandate_id)
    if not mandate:
        return {
            "success": False,
            "error": f"Mandate '{mandate_id}' not found.",
        }

    if mandate.status != MandateStatus.PENDING:
        return {
            "success": False,
            "error": f"Mandate '{mandate_id}' is in status '{mandate.status.value}', only 'pending' mandates can be approved.",
        }

    mandate.status = MandateStatus.ACTIVE
    sign_mandate(mandate, secret=settings.HMAC_SECRET)
    db.save_mandate(mandate)

    audit_logger.log(
        agent_id=mandate.agent_id,
        action=AuditAction.MANDATE_GRANTED,
        mandate_id=mandate.mandate_id,
        amount=mandate.spend_cap,
        reason=f"Mandate manually approved by {approver_role}. HMAC-SHA256 signature attached.",
    )

    return {
        "success": True,
        "mandate_id": mandate.mandate_id,
        "spend_cap": float(mandate.spend_cap),
        "status": mandate.status.value,
        "signature": mandate.signature,
        "message": "Mandate successfully approved and signed.",
    }


@mcp_server.tool()
def revoke_mandate(
    mandate_id: str,
    revoked_by: str,
    reason: str,
) -> Dict[str, Any]:
    """
    Revoke an active or pending spending mandate.
    Revoked mandates immediately fail validation and cannot be used for checkout.
    """
    if not reason or not reason.strip():
        return {
            "success": False,
            "error": "Revocation reason is required and cannot be empty.",
            "error_code": "REASON_REQUIRED",
        }

    mandate = db.get_mandate(mandate_id)
    if not mandate:
        return {
            "success": False,
            "error": f"Mandate '{mandate_id}' not found.",
            "error_code": "MANDATE_NOT_FOUND",
        }

    if mandate.status == MandateStatus.REVOKED:
        return {
            "success": False,
            "error": f"Mandate '{mandate_id}' is already revoked.",
            "error_code": "ALREADY_REVOKED",
        }

    if mandate.status == MandateStatus.EXECUTED:
        return {
            "success": False,
            "error": f"Cannot revoke an executed mandate '{mandate_id}'.",
            "error_code": "CANNOT_REVOKE_EXECUTED",
        }

    if mandate.status == MandateStatus.EXPIRED:
        return {
            "success": False,
            "error": f"Cannot revoke an expired mandate '{mandate_id}'.",
            "error_code": "CANNOT_REVOKE_EXPIRED",
        }

    if mandate.status not in (MandateStatus.ACTIVE, MandateStatus.PENDING):
        return {
            "success": False,
            "error": f"Cannot revoke mandate '{mandate_id}' in status '{mandate.status.value}'.",
            "error_code": "INVALID_STATUS_FOR_REVOCATION",
        }

    # Set status to revoked without regenerating or touching signature
    db.update_mandate_status(mandate_id, MandateStatus.REVOKED)

    # Log mandate_revoked event to audit log
    audit_logger.log(
        agent_id=mandate.agent_id,
        action=AuditAction.MANDATE_REVOKED,
        mandate_id=mandate.mandate_id,
        amount=mandate.spend_cap,
        reason=f"Mandate revoked by {revoked_by}: {reason.strip()}",
    )

    return {
        "success": True,
        "mandate_id": mandate.mandate_id,
        "status": MandateStatus.REVOKED.value,
        "revoked_by": revoked_by,
        "reason": reason.strip(),
        "message": f"Mandate '{mandate_id}' has been successfully revoked.",
    }


@mcp_server.tool()
def explain_mandate_decision(
    mandate_id: str,
    requested_amount: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Read-only inspection tool explaining why a mandate would pass or fail checkout.
    Evaluates individual checks (signature authenticity, status, merchant scope, expiry, cap)
    and returns a structured diagnostic breakdown without performing checkout or writing audit logs.
    """
    mandate = db.get_mandate(mandate_id)
    amount_decimal = Decimal(str(requested_amount)) if requested_amount is not None else None
    return explain_mandate(
        mandate=mandate,
        requested_amount=amount_decimal,
        secret=settings.HMAC_SECRET,
        expected_merchant_id=settings.MERCHANT_ID,
    )


@mcp_server.tool()
def execute_checkout(
    cart_id: str,
    mandate_id: str,
) -> Dict[str, Any]:
    """
    Mandate-gated checkout execution.
    Deterministic gatekeeper: strictly verifies the HMAC signature, expiry, and spend cap
    before contacting Razorpay test-mode Orders API.
    """
    cart = db.get_cart(cart_id)
    if not cart:
        return {
            "success": False,
            "error": f"Cart '{cart_id}' not found.",
            "error_code": "CART_NOT_FOUND",
        }

    mandate = db.get_mandate(mandate_id)
    agent_id = mandate.agent_id if mandate else "unknown_agent"

    # Audit: Log checkout attempted
    audit_logger.log(
        agent_id=agent_id,
        action=AuditAction.CHECKOUT_ATTEMPTED,
        mandate_id=mandate_id,
        amount=cart.total,
        reason=f"Agent attempted checkout for cart '{cart_id}' totaling Rs {cart.total:,.2f} against mandate '{mandate_id}'",
    )

    # Deterministic Choke Point: Validate mandate
    validation = validate_mandate(
        mandate=mandate,
        requested_amount=cart.total,
        secret=settings.HMAC_SECRET,
        expected_merchant_id=settings.MERCHANT_ID,
    )

    if not validation.is_valid:
        # Audit: Log rejection
        audit_logger.log(
            agent_id=agent_id,
            action=AuditAction.CHECKOUT_REJECTED,
            mandate_id=mandate_id,
            amount=cart.total,
            reason=validation.reason,
        )
        return {
            "success": False,
            "error": validation.reason,
            "error_code": validation.error_code,
            "cart_total": float(cart.total),
            "mandate_cap": float(mandate.spend_cap) if mandate else None,
            "path_forward": (
                f"Path forward: Request a higher mandate with cap >= Rs {cart.total:,.2f}"
                if validation.error_code == "SPEND_CAP_EXCEEDED"
                else "Path forward: Request a valid active mandate."
            ),
        }

    # Validation PASSED: Proceed to Razorpay test-mode Order creation
    try:
        order_res = razorpay_client.create_order(
            amount=cart.total,
            currency=cart.currency,
            receipt=cart.cart_id,
            notes={
                "mandate_id": mandate.mandate_id,
                "agent_id": mandate.agent_id,
                "cart_id": cart.cart_id,
            },
        )
        order_id = order_res["order_id"]
    except Exception as e:
        # If Razorpay client is not configured in unit tests or keys fail, handle gracefully
        logger.error(f"Razorpay order creation failed: {e}")
        # When running in mock test mode without real API keys
        order_id = f"order_mock_{cart.cart_id[-6:]}"
        if razorpay_client.is_configured:
            # If keys were configured and real API failed, fail closed
            audit_logger.log(
                agent_id=agent_id,
                action=AuditAction.CHECKOUT_REJECTED,
                mandate_id=mandate_id,
                amount=cart.total,
                reason=f"Payment gateway error: {e}",
            )
            return {
                "success": False,
                "error": f"Payment gateway error: {e}",
                "error_code": "PAYMENT_GATEWAY_ERROR",
            }

    # Update mandate status to EXECUTED to prevent replay reuse
    db.update_mandate_status(mandate.mandate_id, MandateStatus.EXECUTED)

    # Audit: Log successful execution
    audit_logger.log(
        agent_id=agent_id,
        action=AuditAction.CHECKOUT_EXECUTED,
        mandate_id=mandate_id,
        amount=cart.total,
        reason=f"Checkout authorized and executed successfully. Razorpay Order created: {order_id}",
    )

    return {
        "success": True,
        "order_id": order_id,
        "amount": float(cart.total),
        "currency": cart.currency,
        "mandate_id": mandate.mandate_id,
        "cart_id": cart.cart_id,
        "message": f"Checkout successful! Razorpay order '{order_id}' created for Rs {cart.total:,.2f}.",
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
    limit_int = int(limit) if limit is not None else 50
    entries = audit_logger.query(limit=limit_int, action=action, agent_id=agent_id)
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
