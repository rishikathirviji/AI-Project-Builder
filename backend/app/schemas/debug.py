from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

IssueSeverity = Literal["Critical", "High", "Medium", "Low", "Info"]
AnalysisSource = Literal["static", "ai_demo", "ai_live"]
FixStatus = Literal["pending", "approved", "rejected", "applied"]
ConfidenceLevel = Literal["High", "Medium", "Low"]


class DebugScanRequest(BaseModel):
    """Payload to start a workspace debugging scan."""

    model_config = ConfigDict(extra="forbid")

    workspace_id: str = Field(min_length=1, max_length=64)


class DebugFixDecisionRequest(BaseModel):
    """Payload to explicitly approve or reject a proposed fix."""

    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject"]


class DebugFindingResponse(BaseModel):
    """A single static or AI-detected issue and optional fix preview."""

    id: str
    scan_id: str
    workspace_id: str
    file_path: str
    line_start: int | None = None
    line_end: int | None = None
    severity: IssueSeverity
    source: AnalysisSource
    title: str
    explanation: str
    suggested_correction: str
    confidence: ConfidenceLevel
    fix_status: FixStatus
    original_code: str | None = None
    proposed_code: str | None = None
    diff_text: str | None = None


class DebugDiffResponse(BaseModel):
    """Original vs proposed code diff for a finding."""

    finding_id: str
    file_path: str
    fix_status: FixStatus
    original_code: str
    proposed_code: str
    diff_text: str


class DebugScanResponse(BaseModel):
    """Complete debugging scan summary and findings."""

    id: str
    owner_id: str
    workspace_id: str
    provider_mode: str
    provider_label: str
    is_demo: bool
    scanned_files: list[str]
    skipped_files: list[str]
    findings: list[DebugFindingResponse]
    created_at: datetime
