import json
from decimal import Decimal
import pytest

from mandatemcp.server.tools import request_mandate
from mandatemcp.ap2_export import export_as_ap2_mandate


class TestAP2Export:
    def test_export_as_ap2_mandate_format_and_fields(self):
        # 1. Issue a valid mandate
        mandate_res = request_mandate(agent_id="ap2_tester_agent", requested_cap=1750.00, ttl_seconds=1800)
        mandate_id = mandate_res["mandate_id"]

        # 2. Export as AP2 JSON string
        ap2_json = export_as_ap2_mandate(mandate_id=mandate_id)
        assert isinstance(ap2_json, str)

        # 3. Assert valid JSON containing id, cap, and expiry
        parsed = json.loads(ap2_json)
        assert parsed["mandate_id"] == mandate_id
        assert parsed["protocol"] == "AP2/1.0"
        assert parsed["scope"]["limit"]["max_amount"] == 1750.00
        assert parsed["scope"]["limit"]["currency"] == "INR"
        assert "expires_at" in parsed["temporal_validity"]
        assert parsed["subject"]["agent_id"] == "ap2_tester_agent"
        assert parsed["cryptographic_proof"]["algorithm"] == "HMAC-SHA256"
        assert parsed["cryptographic_proof"]["proof_value"] != ""
        assert parsed["cryptographic_proof"]["proof_value"] == mandate_res["signature"]
        assert len(parsed["cryptographic_proof"]["proof_value"]) == 64

    def test_export_non_existent_mandate_raises_error(self):
        with pytest.raises(ValueError, match="not found"):
            export_as_ap2_mandate(mandate_id="mandate_unknown_404")
