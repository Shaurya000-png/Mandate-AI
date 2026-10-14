from decimal import Decimal
import pytest

from mandatemcp.db import db
from mandatemcp.models import MandateStatus, AuditAction
from mandatemcp.server.tools import (
    create_cart,
    request_mandate,
    approve_mandate,
    revoke_mandate,
    execute_checkout,
    get_audit_log,
)


class TestMandateRevocation:
    def test_revoke_active_mandate_blocks_checkout(self):
        # 1. Request active mandate (under threshold)
        mandate_res = request_mandate(agent_id="buyer_revoke_test_1", requested_cap=1200.00)
        mandate_id = mandate_res["mandate_id"]
        assert mandate_res["status"] == MandateStatus.ACTIVE.value

        # 2. Create cart within cap
        cart_res = create_cart(["prod_ms_02"])  # 799.00
        cart_id = cart_res["cart_id"]

        # 3. Revoke mandate
        rev_res = revoke_mandate(
            mandate_id=mandate_id,
            revoked_by="merchant_security",
            reason="Suspected compromised agent key",
        )
        assert rev_res["success"] is True
        assert rev_res["status"] == MandateStatus.REVOKED.value
        assert rev_res["revoked_by"] == "merchant_security"

        # Confirm in DB
        mandate_in_db = db.get_mandate(mandate_id)
        assert mandate_in_db.status == MandateStatus.REVOKED

        # 4. Attempt checkout with revoked mandate -> must fail with standard not-active path
        checkout_res = execute_checkout(cart_id=cart_id, mandate_id=mandate_id)
        assert checkout_res["success"] is False
        assert checkout_res["error_code"] == "MANDATE_NOT_ACTIVE"
        assert "status is 'revoked'" in checkout_res["error"]

    def test_revoke_already_revoked_mandate_rejected(self):
        # 1. Request and revoke mandate
        mandate_res = request_mandate(agent_id="buyer_revoke_test_2", requested_cap=1000.00)
        mandate_id = mandate_res["mandate_id"]
        revoke_mandate(mandate_id=mandate_id, revoked_by="admin", reason="First revocation")

        # 2. Attempt second revocation
        second_rev = revoke_mandate(mandate_id=mandate_id, revoked_by="admin", reason="Duplicate revocation")
        assert second_rev["success"] is False
        assert second_rev["error_code"] == "ALREADY_REVOKED"
        assert "already revoked" in second_rev["error"]

    def test_revoke_executed_mandate_rejected(self):
        # 1. Request mandate and execute checkout
        mandate_res = request_mandate(agent_id="buyer_revoke_test_3", requested_cap=1500.00)
        mandate_id = mandate_res["mandate_id"]
        cart_res = create_cart(["prod_ms_02"])
        checkout_res = execute_checkout(cart_id=cart_res["cart_id"], mandate_id=mandate_id)
        assert checkout_res["success"] is True

        # Confirm mandate status is EXECUTED
        assert db.get_mandate(mandate_id).status == MandateStatus.EXECUTED

        # 2. Attempt to revoke executed mandate
        rev_res = revoke_mandate(mandate_id=mandate_id, revoked_by="merchant", reason="Late revocation attempt")
        assert rev_res["success"] is False
        assert rev_res["error_code"] == "CANNOT_REVOKE_EXECUTED"
        assert "executed" in rev_res["error"]

    def test_revoke_audit_log_entry(self):
        agent_id = "buyer_revoke_audit_test"
        mandate_res = request_mandate(agent_id=agent_id, requested_cap=1800.00)
        mandate_id = mandate_res["mandate_id"]

        reason_text = "Customer requested cancellation of mandate"
        rev_res = revoke_mandate(mandate_id=mandate_id, revoked_by="support_agent_07", reason=reason_text)
        assert rev_res["success"] is True

        logs = get_audit_log(agent_id=agent_id)
        actions = [l["action"] for l in logs]
        assert AuditAction.MANDATE_REVOKED.value in actions

        rev_entry = next(l for l in logs if l["action"] == AuditAction.MANDATE_REVOKED.value)
        assert rev_entry["mandate_id"] == mandate_id
        assert "support_agent_07" in rev_entry["reason"]
        assert reason_text in rev_entry["reason"]
        assert rev_entry["amount"] == 1800.00

    def test_revoke_pending_mandate(self):
        # Mandate over threshold -> PENDING
        mandate_res = request_mandate(agent_id="buyer_revoke_test_4", requested_cap=4500.00)
        mandate_id = mandate_res["mandate_id"]
        assert mandate_res["status"] == MandateStatus.PENDING.value

        # Revoking pending mandate should succeed
        rev_res = revoke_mandate(mandate_id=mandate_id, revoked_by="merchant_risk", reason="High risk request")
        assert rev_res["success"] is True
        assert rev_res["status"] == MandateStatus.REVOKED.value
        assert db.get_mandate(mandate_id).status == MandateStatus.REVOKED
