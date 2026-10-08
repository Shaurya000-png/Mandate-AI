from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field


class MandateStatus(str, Enum):
    PENDING = "pending"
    ACTIVE = "active"
    EXPIRED = "expired"
    REVOKED = "revoked"
    EXECUTED = "executed"


class AuditAction(str, Enum):
    MANDATE_REQUESTED = "mandate_requested"
    MANDATE_GRANTED = "mandate_granted"
    MANDATE_REJECTED = "mandate_rejected"
    MANDATE_REVOKED = "mandate_revoked"
    CHECKOUT_ATTEMPTED = "checkout_attempted"
    CHECKOUT_EXECUTED = "checkout_executed"
    CHECKOUT_REJECTED = "checkout_rejected"


class Product(BaseModel):
    product_id: str
    name: str
    description: Optional[str] = ""
    price: Decimal = Field(..., decimal_places=2)
    currency: str = "INR"
    stock: int = 0


class Cart(BaseModel):
    cart_id: str
    product_ids: List[str]
    total: Decimal = Field(..., decimal_places=2)
    currency: str = "INR"
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class Mandate(BaseModel):
    mandate_id: str
    agent_id: str
    merchant_id: str
    spend_cap: Decimal = Field(..., decimal_places=2)
    currency: str = "INR"
    issued_at: datetime
    expires_at: datetime
    signature: str = ""
    status: MandateStatus = MandateStatus.PENDING


class AuditEntry(BaseModel):
    entry_id: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    mandate_id: Optional[str] = None
    agent_id: str
    action: AuditAction
    amount: Optional[Decimal] = None
    reason: str
