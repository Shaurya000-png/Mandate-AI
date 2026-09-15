from decimal import Decimal
import pytest

from mandatemcp.db import Database, SEED_PRODUCTS
from mandatemcp.server.tools import (
    list_products,
    get_price,
    create_cart,
    request_mandate,
    get_audit_log,
)
from mandatemcp.models import MandateStatus


class TestCatalogAndCartTools:
    def test_list_products_returns_seeded_catalog(self):
        products = list_products()
        assert len(products) >= len(SEED_PRODUCTS)
        ids = [p["product_id"] for p in products]
        assert "prod_kb_01" in ids
        assert "prod_ms_02" in ids
        assert "prod_hub_03" in ids

    def test_get_price_existing_product(self):
        result = get_price("prod_kb_01")
        assert result["found"] is True
        assert result["name"] == "Ergonomic Mechanical Keyboard"
        assert result["price"] == 1499.00
        assert result["stock"] > 0

    def test_get_price_non_existent_product(self):
        result = get_price("prod_invalid_999")
        assert result["found"] is False
        assert "not found" in result["error"].lower()

    def test_create_cart_happy_path_calculates_sum(self):
        # Keyboard (1499) + Mouse (799) = 2298.00
        result = create_cart(["prod_kb_01", "prod_ms_02"])
        assert result["success"] is True
        assert result["cart_id"].startswith("cart_")
        assert result["total"] == 2298.00
        assert result["item_count"] == 2

    def test_create_cart_empty_list_fails(self):
        result = create_cart([])
        assert result["success"] is False
        assert "cannot be empty" in result["error"]

    def test_create_cart_invalid_product_fails(self):
        result = create_cart(["prod_kb_01", "non_existent_id"])
        assert result["success"] is False
        assert "not found" in result["error"]


class TestMandateAndAuditTools:
    def test_request_mandate_auto_approval_under_threshold(self):
        # Under 2000 threshold
        res = request_mandate(agent_id="test_agent_alpha", requested_cap=1200.00, ttl_seconds=600)
        assert res["status"] == MandateStatus.ACTIVE.value
        assert res["signature"] != ""
        assert res["spend_cap"] == 1200.00
        assert res["mandate_id"].startswith("mandate_")

    def test_request_mandate_pending_above_threshold(self):
        # Over 2000 threshold
        res = request_mandate(agent_id="test_agent_alpha", requested_cap=3500.00, ttl_seconds=600)
        assert res["status"] == MandateStatus.PENDING.value
        assert res["signature"] == ""
        assert "PENDING" in res["message"]

    def test_get_audit_log_captures_events(self):
        # Trigger an action
        agent = "audit_probe_agent"
        request_mandate(agent_id=agent, requested_cap=500.00)
        
        logs = get_audit_log(agent_id=agent)
        assert len(logs) >= 1
        actions = [entry["action"] for entry in logs]
        assert "mandate_requested" in actions
        for entry in logs:
            assert entry["reason"] != ""
            assert entry["agent_id"] == agent
