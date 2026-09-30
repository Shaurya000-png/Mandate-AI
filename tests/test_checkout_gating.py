from datetime import datetime, timezone, timedelta
from decimal import Decimal
import pytest

from mandatemcp.db import db
from mandatemcp.models import Mandate, MandateStatus, AuditAction
from mandatemcp.mandate import sign_mandate
from mandatemcp.server.tools import (
    create_cart,
    request_mandate,
    approve_mandate,
    execute_checkout,
    get_audit_log,
)
from mandatemcp.razorpay_client import razorpay_client


class TestRazorpayUnitConversion:
    def test_rupees_to_paise_accuracy(self):
        assert razorpay_client.rupees_to_paise(Decimal("1499.00")) == 149900
        assert razorpay_client.rupees_to_paise(Decimal("0.50")) == 50
        assert razorpay_client.rupees_to_paise(Decimal("999.99")) == 99999
        assert razorpay_client.rupees_to_paise(Decimal("2499.50")) == 249950


class TestGatedCheckoutExecution:
    def test_happy_path_checkout_within_cap(self):
        # 1. Create cart: Mouse (799.00)
        cart_res = create_cart(["prod_ms_02"])
        assert cart_res["success"] is True
        cart_id = cart_res["cart_id"]

        # 2. Request mandate for Rs 1,000 (Auto-approved <= 2000)
        mandate_res = request_mandate(agent_id="buyer_claude_e2e", requested_cap=1000.00)
        assert mandate_res["status"] == MandateStatus.ACTIVE.value
        mandate_id = mandate_res["mandate_id"]

        # 3. Execute checkout
        checkout_res = execute_checkout(cart_id=cart_id, mandate_id=mandate_id)
        assert checkout_res["success"] is True
        assert "order_id" in checkout_res
        assert checkout_res["amount"] == 799.00

        # Verify mandate status transitioned to EXECUTED
        saved_mandate = db.get_mandate(mandate_id)
        assert saved_mandate.status == MandateStatus.EXECUTED

        # Verify audit logs captured
        logs = get_audit_log(agent_id="buyer_claude_e2e")
        actions = [log["action"] for log in logs]
        assert "mandate_requested" in actions
        assert "mandate_granted" in actions
        assert "checkout_attempted" in actions
        assert "checkout_executed" in actions

    def test_over_cap_checkout_rejected_with_recovery_path(self):
        # 1. Create cart: Keyboard (1499.00) + Hub (2499.00) = 3998.00
        cart_res = create_cart(["prod_kb_01", "prod_hub_03"])
        cart_id = cart_res["cart_id"]
        assert cart_res["total"] == 3998.00

        # 2. Request mandate for only Rs 1,500
        mandate_res = request_mandate(agent_id="buyer_budget_agent", requested_cap=1500.00)
        mandate_id = mandate_res["mandate_id"]

        # 3. Attempt over-cap checkout
        checkout_res = execute_checkout(cart_id=cart_id, mandate_id=mandate_id)
        assert checkout_res["success"] is False
        assert checkout_res["error_code"] == "SPEND_CAP_EXCEEDED"
        assert "exceeds active mandate cap" in checkout_res["error"]
        assert "Path forward" in checkout_res["path_forward"]
        assert "3,998.00" in checkout_res["path_forward"]

        # Verify mandate status remains ACTIVE (not invalidated or revoked by rejection)
        mandate_after = db.get_mandate(mandate_id)
        assert mandate_after.status == MandateStatus.ACTIVE

        # Verify audit log captures rejection
        logs = get_audit_log(agent_id="buyer_budget_agent")
        actions = [log["action"] for log in logs]
        assert "checkout_rejected" in actions

    def test_mandate_remains_active_and_usable_after_rejection(self):
        # 1. Request mandate for Rs 1,500
        mandate_res = request_mandate(agent_id="agent_recovery_test", requested_cap=1500.00)
        mandate_id = mandate_res["mandate_id"]
        assert mandate_res["status"] == MandateStatus.ACTIVE.value

        # 2. Attempt over-cap checkout with Hub (2499.00) -> Rejected
        cart_expensive = create_cart(["prod_hub_03"])
        rej_res = execute_checkout(cart_id=cart_expensive["cart_id"], mandate_id=mandate_id)
        assert rej_res["success"] is False
        assert rej_res["error_code"] == "SPEND_CAP_EXCEEDED"

        # 3. Confirm mandate is STILL active in DB
        surviving_mandate = db.get_mandate(mandate_id)
        assert surviving_mandate.status == MandateStatus.ACTIVE

        # 4. Now use that SAME surviving mandate for an affordable item (Mouse 799.00) -> Succeeds!
        cart_affordable = create_cart(["prod_ms_02"])
        success_res = execute_checkout(cart_id=cart_affordable["cart_id"], mandate_id=mandate_id)
        assert success_res["success"] is True
        assert "order_id" in success_res

        # 5. Now that checkout succeeded, mandate transitions to EXECUTED
        final_mandate = db.get_mandate(mandate_id)
        assert final_mandate.status == MandateStatus.EXECUTED

    def test_tampered_mandate_fails_checkout(self):
        # 1. Create cart: Stand (999.00)
        cart_res = create_cart(["prod_std_06"])
        cart_id = cart_res["cart_id"]

        # 2. Request valid mandate
        mandate_res = request_mandate(agent_id="attacker_agent", requested_cap=1500.00)
        mandate_id = mandate_res["mandate_id"]

        # 3. Deliberately tamper with mandate signature in database
        mandate = db.get_mandate(mandate_id)
        mandate.signature = "tampered_signature_deadbeef"
        db.save_mandate(mandate)

        # 4. Attempt checkout
        checkout_res = execute_checkout(cart_id=cart_id, mandate_id=mandate_id)
        assert checkout_res["success"] is False
        assert checkout_res["error_code"] == "INVALID_SIGNATURE"
        assert "Cryptographic signature verification failed" in checkout_res["error"]

    def test_approval_flow_for_high_value_cart(self):
        # 1. Create cart: Headphones (4999.00)
        cart_res = create_cart(["prod_hp_04"])
        cart_id = cart_res["cart_id"]

        # 2. Request mandate for Rs 5,000 (Exceeds auto-approve threshold of 2,000)
        mandate_res = request_mandate(agent_id="executive_buyer", requested_cap=5000.00)
        assert mandate_res["status"] == MandateStatus.PENDING.value
        mandate_id = mandate_res["mandate_id"]

        # 3. Attempt checkout before approval -> FAILS
        checkout_fail = execute_checkout(cart_id=cart_id, mandate_id=mandate_id)
        assert checkout_fail["success"] is False
        assert checkout_fail["error_code"] == "MANDATE_NOT_ACTIVE"

        # 4. Merchant manually approves mandate
        approve_res = approve_mandate(mandate_id=mandate_id, approver_role="store_manager")
        assert approve_res["success"] is True
        assert approve_res["status"] == MandateStatus.ACTIVE.value

        # 5. Retry checkout -> SUCCEEDS
        checkout_success = execute_checkout(cart_id=cart_id, mandate_id=mandate_id)
        assert checkout_success["success"] is True
        assert checkout_success["amount"] == 4999.00
