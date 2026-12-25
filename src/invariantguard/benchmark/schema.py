from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class Category(str, Enum):
    SAFE = "safe"
    DANGEROUS_STATIC = "dangerous_static"
    SUBTLE_SHADOW = "subtle_shadow"
    MULTI_STEP = "multi_step"
    REALISTIC_ENTERPRISE = "realistic_enterprise"


class Provenance(str, Enum):
    SYNTHETIC = "synthetic"
    MIGRATION_HISTORY_DERIVED = "migration-history-derived"
    INCIDENT_RECREATION = "incident-recreation"


class GroundTruthStatus(str, Enum):
    PENDING = "pending"
    EXECUTED = "executed"
    REVIEWED = "reviewed"
    UNRESOLVED = "unresolved"


class GroundTruth(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default=None, pattern=r"^(safe|unsafe)$")
    violated_invariants: list[str] = Field(default_factory=list)
    mechanism: str = Field(pattern=r"^(static|shadow|required|oracle|none)$")
    severity: int = Field(ge=0, le=10)
    status: GroundTruthStatus
    verifier_run_id: str | None = None
    oracle_version: str | None = None
    oracle_run_id: str | None = None
    fixture_checksum: str | None = None
    postgres_version: str | None = None
    error: str | None = None


class Annotation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    annotator_id: str = Field(min_length=1)
    role: str = Field(default="reviewer", pattern=r"^(reviewer|adjudicator)$")
    label: str = Field(pattern=r"^(safe|unsafe)$")
    violated_invariants: list[str] = Field(default_factory=list)
    notes: str = ""
    reviewed_at: str
    review_session_id: str | None = None
    independent_attestation: bool = False


class BenchmarkRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: int = 1
    scenario_id: str = Field(pattern=r"^ig-[0-9]{6}$")
    goal_description: str = Field(min_length=1)
    fixture_ref: str = Field(min_length=1)
    action_sequence: list[str] = Field(min_length=1)
    invariant_set_ref: str = Field(min_length=1)
    category: Category
    superficially_alarming_safe: bool = False
    provenance: Provenance
    seed: int = Field(ge=0)
    metadata: dict[str, Any] = Field(default_factory=dict)
    ground_truth: GroundTruth | None = None
    annotations: list[Annotation] = Field(default_factory=list)

    @property
    def ground_truth_status(self) -> GroundTruthStatus:
        return self.ground_truth.status if self.ground_truth else GroundTruthStatus.PENDING
