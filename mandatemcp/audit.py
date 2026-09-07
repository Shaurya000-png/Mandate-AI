from decimal import Decimal
from typing import List, Optional

from mandatemcp.db import db, Database
from mandatemcp.models import AuditAction, AuditEntry


class AuditLogger:
    def __init__(self, database: Optional[Database] = None):
        self.db = database or db

    def log(
        self,
        agent_id: str,
        action: AuditAction,
        reason: str,
        mandate_id: Optional[str] = None,
        amount: Optional[Decimal] = None,
    ) -> AuditEntry:
        """
        Appends an immutable audit entry to the audit log.
        """
        if not reason or not reason.strip():
            reason = "Action recorded without explicit reason description."
        return self.db.log_audit(
            agent_id=agent_id,
            action=action,
            reason=reason,
            mandate_id=mandate_id,
            amount=amount,
        )

    def query(
        self,
        limit: int = 50,
        action: Optional[str] = None,
        agent_id: Optional[str] = None,
    ) -> List[AuditEntry]:
        """
        Queries recent audit log entries.
        """
        return self.db.get_audit_logs(limit=limit, action=action, agent_id=agent_id)


# Default shared audit logger instance
audit_logger = AuditLogger()
