from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


WORKER_ROLES: tuple[str, ...] = (
    "architect",
    "systems_coder",
    "economy_balancer",
    "encounter_designer",
    "asset_integrator",
    "qa_verifier",
)


class TicketStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    BLOCKED_BY_ESCALATION = "blocked_by_escalation"
    COMPLETED = "completed"
    FAILED = "failed"
    ESCALATED = "escalated"


@dataclass
class TicketRecord:
    contract: dict[str, Any]
    status: TicketStatus = TicketStatus.PENDING
    attempts: int = 0
    last_error: str | None = None
    receipt: dict[str, Any] | None = None
    remediation_ticket_id: str | None = None
    resolutions: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class StagedCommit:
    updated_state: dict[str, Any]
    previous_state_hash: str
    new_state_hash: str


class ReceiptSchemaValidationError(Exception):
    """Raised when a handoff_receipt fails schema validation prior to staging."""


class HandoffValidationError(Exception):
    """Raised when artifact alignment, file integrity, schema, or diff checks fail."""


class ArtifactContractMismatchError(HandoffValidationError):
    """Raised when produced_artifacts do not match contract.expected_artifacts."""


class ArtifactFileIntegrityError(HandoffValidationError):
    """Raised when a produced artifact file is missing or mismatches sha256/size_bytes."""


class ArtifactSchemaValidationError(HandoffValidationError):
    """Raised when a produced artifact fails its schema_ref validation."""


class VerificationFailedError(Exception):
    """Raised when verification_report.overall_passed is False."""
