from datetime import datetime, timezone, timedelta
from decimal import Decimal
import pytest

from mandatemcp.db import db
from mandatemcp.models import Mandate, MandateStatus
from mandatemcp.server.tools import (
    request_mandate,
    explain_mandate_decision,
    get_audit_log,
)


class TestExplainMandateDecision:
    def test_explain_valid_in_cap_mandate_all_checks_pass(self):
        mandate_res = request_mandate(agent_id="agent_explain_test", requested_cap=1500.00)
        mandate_id = mandate_res["mandate_id"]

        explanation = explain_mandate_decision(mandate_id=mandate_id, requested_amount=1200.00)
        assert explanation["overall_verdict"] == "VALID"
        assert explanation["mandate_id"] == mandate_id
        
        checks = {c["check"]: c for c in explanation["checks"]}
        assert checks["signature"]["result"] == "pass"
        assert checks["status"]["result"] == "pass"
        assert checks["merchant_scope"]["result"] == "pass"
        assert checks["expiry"]["result"] == "pass"
        assert checks["spend_cap"]["result"] == "pass"

    def test_explain_tampered_mandate_signature_fails_others_evaluated(self):
        mandate_res = request_mandate(agent_id="agent_explain_tamper", requested_cap=1500.00)
        mandate_id = mandate_res["mandate_id"]

        # Tamper with signature in DB
        mandate = db.get_mandate(mandate_id)
        mandate.signature = "forged_signature_000000000000000000000000000000000000000000000000"
        db.save_mandate(mandate)

        explanation = explain_mandate_decision(mandate_id=mandate_id, requested_amount=1000.00)
        assert explanation["overall_verdict"] == "INVALID"
        
        checks = {c["check"]: c for c in explanation["checks"]}
        assert checks["signature"]["result"] == "fail"
        assert "verification failed" in checks["signature"]["reason"].lower()
        # Other checks are still evaluated and not aborted
        assert checks["status"]["result"] == "pass"
        assert checks["merchant_scope"]["result"] == "pass"
        assert checks["expiry"]["result"] == "pass"
        assert checks["spend_cap"]["result"] == "pass"

    def test_explain_over_cap_amount_only_cap_fails(self):
        mandate_res = request_mandate(agent_id="agent_explain_overcap", requested_cap=1500.00)
        mandate_id = mandate_res["mandate_id"]

        explanation = explain_mandate_decision(mandate_id=mandate_id, requested_amount=4999.00)
        assert explanation["overall_verdict"] == "INVALID"
        
        checks = {c["check"]: c for c in explanation["checks"]}
        assert checks["signature"]["result"] == "pass"
        assert checks["status"]["result"] == "pass"
        assert checks["merchant_scope"]["result"] == "pass"
        assert checks["expiry"]["result"] == "pass"
        assert checks["spend_cap"]["result"] == "fail"
        assert "exceeds" in checks["spend_cap"]["reason"]
        assert "4,999.00" in checks["spend_cap"]["reason"]

    def test_explain_is_strictly_read_only_and_writes_no_audit_logs(self):
        agent_id = "agent_explain_audit_probe"
        mandate_res = request_mandate(agent_id=agent_id, requested_cap=1000.00)
        mandate_id = mandate_res["mandate_id"]

        # Capture log count after mandate issuance
        logs_before = get_audit_log(agent_id=agent_id)
        count_before = len(logs_before)

        # Call explain multiple times with different amounts
        explain_mandate_decision(mandate_id=mandate_id, requested_amount=500.00)
        explain_mandate_decision(mandate_id=mandate_id, requested_amount=2500.00)
        explain_mandate_decision(mandate_id=mandate_id, requested_amount=None)

        # Verify audit log count has not changed
        logs_after = get_audit_log(agent_id=agent_id)
        assert len(logs_after) == count_before

    def test_explain_without_requested_amount_returns_standing(self):
        mandate_res = request_mandate(agent_id="agent_explain_standing", requested_cap=1500.00)
        mandate_id = mandate_res["mandate_id"]

        explanation = explain_mandate_decision(mandate_id=mandate_id)
        assert explanation["overall_verdict"] == "VALID"
        checks = {c["check"]: c for c in explanation["checks"]}
        assert checks["spend_cap"]["result"] == "info"
        assert "No specific checkout amount evaluated" in checks["spend_cap"]["reason"]

    def test_explain_non_existent_mandate(self):
        explanation = explain_mandate_decision(mandate_id="mandate_non_existent_999")
        assert explanation["overall_verdict"] == "INVALID"
        assert explanation["checks"][0]["check"] == "existence"
        assert explanation["checks"][0]["result"] == "fail"
