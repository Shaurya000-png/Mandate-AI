"""
MandateMCP AP2 Export Module.

This module provides a standalone utility to export MandateMCP's internal mandate
into the structural format of Google's Agent Payments Protocol (AP2) mandate representation.

NOTE: This is a pitch reference artifact demonstrating protocol compatibility
and is NOT part of the live checkout gating execution choke point.
"""

import json
from typing import Optional

from mandatemcp.db import db
from mandatemcp.models import Mandate


def export_as_ap2_mandate(mandate_id: str) -> str:
    """
    Exports a MandateMCP mandate into an AP2-compatible JSON representation.
    """
    mandate: Optional[Mandate] = db.get_mandate(mandate_id)
    if not mandate:
        raise ValueError(f"Mandate '{mandate_id}' not found in data store.")

    ap2_payload = {
        "$schema": "https://schemas.agentpayments.dev/v1alpha1/mandate.json",
        "protocol": "AP2/1.0",
        "mandate_id": mandate.mandate_id,
        "type": "pre_authorized_spend_mandate",
        "subject": {
            "agent_id": mandate.agent_id,
            "type": "autonomous_agent",
        },
        "scope": {
            "merchant": {
                "merchant_id": mandate.merchant_id,
                "domain": "merchant.razorpay.local",
            },
            "limit": {
                "max_amount": float(mandate.spend_cap),
                "currency": mandate.currency,
            },
        },
        "temporal_validity": {
            "issued_at": mandate.issued_at.isoformat(),
            "expires_at": mandate.expires_at.isoformat(),
        },
        "lifecycle": {
            "status": mandate.status.value,
        },
        "cryptographic_proof": {
            "algorithm": "HMAC-SHA256",
            "proof_value": mandate.signature,
        },
    }

    return json.dumps(ap2_payload, indent=2)
