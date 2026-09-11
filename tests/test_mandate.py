from datetime import datetime, timezone, timedelta
from decimal import Decimal
import pytest

from mandatemcp.models import Mandate, MandateStatus
from mandatemcp.mandate import (
    issue_mandate,
    sign_mandate,
    verify_mandate_signature,
    validate_mandate,
    build_canonical_payload,
    compute_hmac_signature,
)


@pytest.fixture
def secret():
    return "test_secure_hmac_secret_key_12345"


@pytest.fixture
def valid_active_mandate(secret):
    now = datetime.now(timezone.utc)
    mandate = Mandate(
        mandate_id="mandate_test_1001",
        agent_id="buyer_claude_01",
        merchant_id="merchant_razorpay_store_01",
        spend_cap=Decimal("1500.00"),
        currency="INR",
        issued_at=now,
        expires_at=now + timedelta(hours=1),
        status=MandateStatus.ACTIVE,
    )
    return sign_mandate(mandate, secret=secret)


class TestMandateSigningAndVerification:
    def test_signature_generation_and_verification_happy_path(self, valid_active_mandate, secret):
        assert valid_active_mandate.signature != ""
        assert verify_mandate_signature(valid_active_mandate, secret=secret) is True

    def test_signature_deterministic_for_same_payload(self, secret):
        now = datetime(2026, 9, 1, 12, 0, 0, tzinfo=timezone.utc)
        payload1 = build_canonical_payload("m_1", "agent_1", "merch_1", Decimal("500.00"), "INR", now, now + timedelta(hours=1))
        payload2 = build_canonical_payload("m_1", "agent_1", "merch_1", Decimal("500.00"), "INR", now, now + timedelta(hours=1))
        
        sig1 = compute_hmac_signature(payload1, secret=secret)
        sig2 = compute_hmac_signature(payload2, secret=secret)
        assert sig1 == sig2

    def test_verify_fails_with_different_secret(self, valid_active_mandate):
        assert verify_mandate_signature(valid_active_mandate, secret="wrong_secret_key") is False

    def test_tampered_signature_string_fails(self, valid_active_mandate, secret):
        valid_active_mandate.signature = "a" * 64
        assert verify_mandate_signature(valid_active_mandate, secret=secret) is False

    def test_tampered_spend_cap_fails_signature(self, valid_active_mandate, secret):
        # Attacker modifies spend_cap from 1500 to 5000 in memory
        valid_active_mandate.spend_cap = Decimal("5000.00")
        assert verify_mandate_signature(valid_active_mandate, secret=secret) is False

    def test_tampered_agent_id_fails_signature(self, valid_active_mandate, secret):
        valid_active_mandate.agent_id = "malicious_agent_02"
        assert verify_mandate_signature(valid_active_mandate, secret=secret) is False

    def test_tampered_expiry_fails_signature(self, valid_active_mandate, secret):
        valid_active_mandate.expires_at = valid_active_mandate.expires_at + timedelta(days=30)
        assert verify_mandate_signature(valid_active_mandate, secret=secret) is False


class TestMandateFailClosedValidation:
    def test_valid_checkout_within_cap(self, valid_active_mandate, secret):
        result = validate_mandate(
            mandate=valid_active_mandate,
            requested_amount=Decimal("1299.00"),
            secret=secret,
            expected_merchant_id="merchant_razorpay_store_01",
        )
        assert result.is_valid is True
        assert result.error_code is None
        assert "valid" in result.reason.lower()

    def test_valid_checkout_exact_cap_boundary(self, valid_active_mandate, secret):
        result = validate_mandate(
            mandate=valid_active_mandate,
            requested_amount=Decimal("1500.00"),
            secret=secret,
            expected_merchant_id="merchant_razorpay_store_01",
        )
        assert result.is_valid is True

    def test_over_cap_amount_rejected_with_path_forward(self, valid_active_mandate, secret):
        result = validate_mandate(
            mandate=valid_active_mandate,
            requested_amount=Decimal("1500.01"),
            secret=secret,
            expected_merchant_id="merchant_razorpay_store_01",
        )
        assert result.is_valid is False
        assert result.error_code == "SPEND_CAP_EXCEEDED"
        assert "exceeds active mandate cap" in result.reason
        assert "Path forward" in result.reason
        assert "1,500.01" in result.reason

    def test_tampered_signature_rejected_during_validation(self, valid_active_mandate, secret):
        valid_active_mandate.signature = valid_active_mandate.signature[:-4] + "dead"
        result = validate_mandate(
            mandate=valid_active_mandate,
            requested_amount=Decimal("500.00"),
            secret=secret,
            expected_merchant_id="merchant_razorpay_store_01",
        )
        assert result.is_valid is False
        assert result.error_code == "INVALID_SIGNATURE"
        assert "Cryptographic signature verification failed" in result.reason

    def test_expired_mandate_rejected(self, valid_active_mandate, secret):
        # Evaluate at a time past expires_at
        future_time = valid_active_mandate.expires_at + timedelta(seconds=1)
        result = validate_mandate(
            mandate=valid_active_mandate,
            requested_amount=Decimal("500.00"),
            current_time=future_time,
            secret=secret,
            expected_merchant_id="merchant_razorpay_store_01",
        )
        assert result.is_valid is False
        assert result.error_code == "MANDATE_EXPIRED"
        assert "Mandate expired at" in result.reason
        assert "Path forward" in result.reason

    def test_pending_mandate_rejected(self, secret):
        now = datetime.now(timezone.utc)
        mandate = Mandate(
            mandate_id="mandate_pending_01",
            agent_id="buyer_01",
            merchant_id="merchant_razorpay_store_01",
            spend_cap=Decimal("5000.00"),
            currency="INR",
            issued_at=now,
            expires_at=now + timedelta(hours=1),
            status=MandateStatus.PENDING,
        )
        # Even if someone signs it, status is pending
        sign_mandate(mandate, secret=secret)
        result = validate_mandate(
            mandate=mandate,
            requested_amount=Decimal("3000.00"),
            secret=secret,
            expected_merchant_id="merchant_razorpay_store_01",
        )
        assert result.is_valid is False
        assert result.error_code == "MANDATE_NOT_ACTIVE"
        assert "status is 'pending'" in result.reason

    def test_revoked_mandate_rejected(self, valid_active_mandate, secret):
        valid_active_mandate.status = MandateStatus.REVOKED
        result = validate_mandate(
            mandate=valid_active_mandate,
            requested_amount=Decimal("500.00"),
            secret=secret,
            expected_merchant_id="merchant_razorpay_store_01",
        )
        assert result.is_valid is False
        assert result.error_code == "MANDATE_NOT_ACTIVE"

    def test_merchant_mismatch_rejected(self, valid_active_mandate, secret):
        result = validate_mandate(
            mandate=valid_active_mandate,
            requested_amount=Decimal("500.00"),
            secret=secret,
            expected_merchant_id="some_other_merchant_99",
        )
        assert result.is_valid is False
        assert result.error_code == "MERCHANT_MISMATCH"

    def test_null_mandate_rejected(self, secret):
        result = validate_mandate(
            mandate=None,
            requested_amount=Decimal("500.00"),
            secret=secret,
        )
        assert result.is_valid is False
        assert result.error_code == "MANDATE_NOT_FOUND"

    def test_negative_or_zero_amount_rejected(self, valid_active_mandate, secret):
        result = validate_mandate(
            mandate=valid_active_mandate,
            requested_amount=Decimal("0.00"),
            secret=secret,
        )
        assert result.is_valid is False
        assert result.error_code == "INVALID_AMOUNT"


class TestMandateIssuanceRules:
    def test_issue_mandate_under_threshold_is_active_and_signed(self, secret):
        mandate = issue_mandate(
            agent_id="buyer_01",
            requested_cap=Decimal("1200.00"),
            ttl_seconds=1800,
            merchant_id="merchant_razorpay_store_01",
            auto_approve_threshold=Decimal("2000.00"),
            secret=secret,
        )
        assert mandate.status == MandateStatus.ACTIVE
        assert mandate.signature != ""
        assert verify_mandate_signature(mandate, secret=secret) is True

    def test_issue_mandate_over_threshold_is_pending(self, secret):
        mandate = issue_mandate(
            agent_id="buyer_01",
            requested_cap=Decimal("3500.00"),
            ttl_seconds=1800,
            merchant_id="merchant_razorpay_store_01",
            auto_approve_threshold=Decimal("2000.00"),
            secret=secret,
        )
        assert mandate.status == MandateStatus.PENDING
        assert mandate.signature == ""  # Not signed until approved
