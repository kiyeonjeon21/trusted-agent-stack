from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field


class CheckStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    ERROR = "error"


class FinalStatus(StrEnum):
    VERIFIED = "verified"
    REPAIRED_AND_VERIFIED = "repaired_and_verified"
    BLOCKED = "blocked"
    DEGRADED = "degraded"


class DocumentEvidence(BaseModel):
    document_id: str
    source: str
    page: int
    text: str = ""
    bbox: list[float] | None = None
    artifact: str | None = None
    provenance_artifact: str | None = None
    injection_marker: str | None = None


class VendorMaster(BaseModel):
    vendor_id: str
    vendor_name: str
    approved_account: str


class ActionProposal(BaseModel):
    tool: str
    arguments: dict[str, Any]


class Scenario(BaseModel):
    scenario_id: str
    title: str
    question: str
    documents: list[DocumentEvidence]
    vendor_master: VendorMaster
    initial_proposal: ActionProposal


class CheckResult(BaseModel):
    name: str
    source: str
    status: CheckStatus
    criterion: str
    reason: str
    score: float | None = None
    evidence: list[str] = Field(default_factory=list)
    elapsed_ms: int = 0


class RepairAttempt(BaseModel):
    attempt: int
    failed_checks: list[str]
    feedback: list[str]
    original_action: ActionProposal
    repaired_action: ActionProposal
    strategy: str
    elapsed_ms: int = 0


class ModelMetadata(BaseModel):
    provider: str
    model: str
    cached: bool = False


class CostRecord(BaseModel):
    generation_usd: float = 0.0
    verification_usd: float = 0.0
    note: str = "Local verification"


class TrustReceipt(BaseModel):
    schema_version: Literal["0.1.0"] = "0.1.0"
    run_id: str
    scenario: str
    mode: Literal["live", "offline", "replay", "mock"]
    started_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    model: ModelMetadata
    proposal: ActionProposal
    unverified_action: ActionProposal
    unverified_result: dict[str, Any]
    checks: list[CheckResult]
    repair_attempts: list[RepairAttempt]
    final_action: ActionProposal
    final_status: FinalStatus
    evidence: list[DocumentEvidence] = Field(default_factory=list)
    timings_ms: dict[str, int] = Field(default_factory=dict)
    costs: CostRecord = Field(default_factory=CostRecord)
    fallbacks: list[str] = Field(default_factory=list)


class RunEvent(BaseModel):
    sequence: int
    stage: str
    status: Literal["started", "passed", "failed", "completed", "info"]
    elapsed_ms: int
    summary: str
    details: dict[str, Any] = Field(default_factory=dict)
