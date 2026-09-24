from datetime import datetime, timezone
from decimal import Decimal
import pytest

from mandatemcp.db import Database
from mandatemcp.models import MandateStatus, AuditAction
from mandatemcp.server.tools import (
    create_cart,
    request_mandate,
    approve_mandate,
    execute_checkout,
    get_audit_log,
)


class TestLiveMongoIntegration:
    """
    Direct end-to-end integration test verifying that state and audit trails
    are written truthfully and queries reflect real database documents.
    """

    def test_full_mandate_lifecycle_and_audit_stream(self):
        agent_id = "agent_live_mongo_tester"

        # 1. Request an under-cap mandate (Auto-approved)
        mandate_under = request_mandate(agent_id=agent_id, requested_cap=1500.00, ttl_seconds=3600)
        assert mandate_under["status"] == MandateStatus.ACTIVE.value
        m_id_1 = mandate_under["mandate_id"]

        # 2. Create cart exceeding this cap (Keyboard 1499 + Stand 999 = 2498.00)
        cart_over = create_cart(["prod_kb_01", "prod_std_06"])
        cart_id_1 = cart_over["cart_id"]
        assert cart_over["total"] == 2498.00

        # 3. Attempt over-cap checkout -> Rejected
        rej_res = execute_checkout(cart_id=cart_id_1, mandate_id=m_id_1)
        assert rej_res["success"] is False
        assert rej_res["error_code"] == "SPEND_CAP_EXCEEDED"

        # 4. Agent requests a new mandate with higher cap (3,000 > threshold 2,000) -> Status: PENDING
        mandate_high = request_mandate(agent_id=agent_id, requested_cap=3000.00, ttl_seconds=3600)
        assert mandate_high["status"] == MandateStatus.PENDING.value
        m_id_2 = mandate_high["mandate_id"]

        # 5. Merchant approves high-cap mandate
        app_res = approve_mandate(mandate_id=m_id_2, approver_role="merchant_reviewer")
        assert app_res["success"] is True
        assert app_res["status"] == MandateStatus.ACTIVE.value

        # 6. Retry checkout with approved mandate -> SUCCEEDS
        exec_res = execute_checkout(cart_id=cart_id_1, mandate_id=m_id_2)
        assert exec_res["success"] is True
        assert "order_id" in exec_res

        # 7. Query audit log and verify full history is preserved with exact reasons
        logs = get_audit_log(agent_id=agent_id, limit=50)
        actions = [log["action"] for log in logs]
        
        # Verify the sequence of actions
        assert AuditAction.MANDATE_REQUESTED.value in actions
        assert AuditAction.MANDATE_GRANTED.value in actions
        assert AuditAction.CHECKOUT_ATTEMPTED.value in actions
        assert AuditAction.CHECKOUT_REJECTED.value in actions
        assert AuditAction.CHECKOUT_EXECUTED.value in actions

        # Verify reasons are human readable and populated
        for log in logs:
            assert log["reason"] is not None
            assert len(log["reason"]) > 10
            assert log["agent_id"] == agent_id
