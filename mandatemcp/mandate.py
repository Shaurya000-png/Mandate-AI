import hashlib
import hmac
import uuid
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from typing import Optional
from dataclasses import dataclass

from mandatemcp.config import settings
from mandatemcp.models import Mandate, MandateStatus


@dataclass
class MandateValidationResult:
    is_valid: bool
    reason: str
    error_code: Optional[str] = None


def normalize_datetime(dt: datetime) -> str:
    """
    Ensure datetime is in UTC and format as canonical ISO 8601 string: YYYY-MM-DDTHH:MM:SSZ
    """
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    # Strip microsecond precision for stable canonical string representation
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def build_canonical_payload(
    mandate_id: str,
    agent_id: str,
    merchant_id: str,
    spend_cap: Decimal,
    currency: str,
    issued_at: datetime,
    expires_at: datetime,
) -> str:
    """
    Constructs a deterministic canonical string representing the mandate fields.
    Format: mandate_id|agent_id|merchant_id|spend_cap|currency|issued_at_iso|expires_at_iso
    """
    cap_str = f"{spend_cap:.2f}"
    issued_str = normalize_datetime(issued_at)
    expires_str = normalize_datetime(expires_at)
    return f"{mandate_id}|{agent_id}|{merchant_id}|{cap_str}|{currency.upper()}|{issued_str}|{expires_str}"


def compute_hmac_signature(payload: str, secret: Optional[str] = None) -> str:
    """
    Computes HMAC-SHA256 signature for the given payload string.
    """
    signing_secret = secret or settings.HMAC_SECRET
    return hmac.new(
        signing_secret.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def sign_mandate(mandate: Mandate, secret: Optional[str] = None) -> Mandate:
    """
    Generates and attaches the HMAC-SHA256 signature to the mandate.
    """
    payload = build_canonical_payload(
        mandate_id=mandate.mandate_id,
        agent_id=mandate.agent_id,
        merchant_id=mandate.merchant_id,
        spend_cap=mandate.spend_cap,
        currency=mandate.currency,
        issued_at=mandate.issued_at,
        expires_at=mandate.expires_at,
    )
    mandate.signature = compute_hmac_signature(payload, secret)
    return mandate


def verify_mandate_signature(mandate: Mandate, secret: Optional[str] = None) -> bool:
    """
    Verifies that the mandate's signature matches the canonical payload.
    Uses constant-time comparison to prevent timing side-channel attacks.
    """
    if not mandate.signature:
        return False
    
    expected_payload = build_canonical_payload(
        mandate_id=mandate.mandate_id,
        agent_id=mandate.agent_id,
        merchant_id=mandate.merchant_id,
        spend_cap=mandate.spend_cap,
        currency=mandate.currency,
        issued_at=mandate.issued_at,
        expires_at=mandate.expires_at,
    )
    expected_signature = compute_hmac_signature(expected_payload, secret)
    return hmac.compare_digest(mandate.signature, expected_signature)


def issue_mandate(
    agent_id: str,
    requested_cap: Decimal,
    ttl_seconds: Optional[int] = None,
    merchant_id: Optional[str] = None,
    auto_approve_threshold: Optional[Decimal] = None,
    secret: Optional[str] = None,
) -> Mandate:
    """
    Issues a new mandate.
    If requested_cap <= auto_approve_threshold, status is set to ACTIVE and signed.
    Otherwise, status is set to PENDING for manual merchant approval.
    """
    m_id = merchant_id or settings.MERCHANT_ID
    threshold = auto_approve_threshold or settings.AUTO_APPROVE_THRESHOLD
    ttl = ttl_seconds or settings.DEFAULT_MANDATE_TTL
    
    now = datetime.now(timezone.utc)
    expires = now + timedelta(seconds=ttl)
    mandate_id = f"mandate_{uuid.uuid4().hex[:12]}"
    
    is_auto_approved = requested_cap <= threshold
    status = MandateStatus.ACTIVE if is_auto_approved else MandateStatus.PENDING
    
    mandate = Mandate(
        mandate_id=mandate_id,
        agent_id=agent_id,
        merchant_id=m_id,
        spend_cap=requested_cap,
        currency="INR",
        issued_at=now,
        expires_at=expires,
        status=status,
    )
    
    # Sign only when active
    if is_auto_approved:
        sign_mandate(mandate, secret)
        
    return mandate


def validate_mandate(
    mandate: Optional[Mandate],
    requested_amount: Decimal,
    current_time: Optional[datetime] = None,
    secret: Optional[str] = None,
    expected_merchant_id: Optional[str] = None,
) -> MandateValidationResult:
    """
    Strict server-side validation choke point. Fails closed on any invalidity.
    Validation Order:
    1. Null check
    2. Amount sanity
    3. Status check (must be ACTIVE)
    4. Merchant scope check
    5. Signature cryptographic authenticity
    6. Expiry check
    7. Spend cap numeric comparison
    """
    if mandate is None:
        return MandateValidationResult(
            is_valid=False,
            reason="Mandate not found or not provided.",
            error_code="MANDATE_NOT_FOUND",
        )

    if requested_amount <= Decimal("0.00"):
        return MandateValidationResult(
            is_valid=False,
            reason=f"Checkout amount must be strictly positive, got {requested_amount}.",
            error_code="INVALID_AMOUNT",
        )

    if mandate.status != MandateStatus.ACTIVE:
        return MandateValidationResult(
            is_valid=False,
            reason=f"Mandate status is '{mandate.status.value}', required 'active'. Path forward: request merchant authorization or a new mandate.",
            error_code="MANDATE_NOT_ACTIVE",
        )

    expected_merchant = expected_merchant_id or settings.MERCHANT_ID
    if mandate.merchant_id != expected_merchant:
        return MandateValidationResult(
            is_valid=False,
            reason=f"Mandate merchant scope mismatch: mandate issued for '{mandate.merchant_id}', attempted checkout at '{expected_merchant}'.",
            error_code="MERCHANT_MISMATCH",
        )

    if not verify_mandate_signature(mandate, secret):
        return MandateValidationResult(
            is_valid=False,
            reason="Cryptographic signature verification failed; mandate signature is missing, forged, or payload was tampered.",
            error_code="INVALID_SIGNATURE",
        )

    now = current_time or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    
    mandate_expiry = mandate.expires_at
    if mandate_expiry.tzinfo is None:
        mandate_expiry = mandate_expiry.replace(tzinfo=timezone.utc)

    if now > mandate_expiry:
        return MandateValidationResult(
            is_valid=False,
            reason=f"Mandate expired at {normalize_datetime(mandate.expires_at)}, current time is {normalize_datetime(now)}. Path forward: request a fresh mandate.",
            error_code="MANDATE_EXPIRED",
        )

    if requested_amount > mandate.spend_cap:
        return MandateValidationResult(
            is_valid=False,
            reason=(
                f"Requested checkout amount Rs {requested_amount:,.2f} exceeds active mandate cap of Rs {mandate.spend_cap:,.2f}. "
                f"Path forward: request a higher mandate with requested_cap >= {requested_amount:,.2f}."
            ),
            error_code="SPEND_CAP_EXCEEDED",
        )

    return MandateValidationResult(
        is_valid=True,
        reason="Mandate is valid, unexpired, authentic, and covers requested amount.",
        error_code=None,
    )
