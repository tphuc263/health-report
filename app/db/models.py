from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


class LabBatch(Base):
    """Represents a single uploaded CSV file of lab results."""

    __tablename__ = "lab_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ready_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    missing_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    review_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    records: Mapped[list[LabRecord]] = relationship(
        "LabRecord",
        back_populates="batch",
        cascade="all, delete-orphan",
        order_by="LabRecord.row_number",
    )


class LabRecord(Base):
    """Represents one row (one lab test entry) inside a LabBatch."""

    __tablename__ = "lab_records"
    __table_args__ = (
        CheckConstraint(
            "status IN ('READY', 'MISSING_DATA', 'NEEDS_REVIEW')",
            name="ck_lab_records_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    batch_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("lab_batches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)

    # Patient metadata from CSV (full_name & phone are PII: never put in URLs or logs)
    client_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    phone: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    dob_raw: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    sex: Mapped[str] = mapped_column(String(16), nullable=False, default="")
    sample_date_raw: Mapped[str] = mapped_column(String(32), nullable=False, default="")

    # Classification & calculation outputs
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    reasons: Mapped[list[dict[str, str]]] = mapped_column(JSON, nullable=False, default=list)
    raw_biomarkers: Mapped[dict[str, dict[str, str]]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    standardized_biomarkers: Mapped[dict[str, float] | None] = mapped_column(JSON, nullable=True)

    chronological_age: Mapped[float | None] = mapped_column(Float, nullable=True)
    biological_age: Mapped[float | None] = mapped_column(Float, nullable=True)
    age_delta: Mapped[float | None] = mapped_column(Float, nullable=True)

    flags: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)

    # Doctor review & approval
    is_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    doctor_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    batch: Mapped[LabBatch] = relationship("LabBatch", back_populates="records")


class NarrativeCache(Base):
    """Deterministic PostgreSQL cache for verified AI narratives (keyed by input SHA-256).

    Stores zero PII: only canonical clinical input hashes, model metadata,
    verified numeric tokens, and the patient-safe narrative text.
    """

    __tablename__ = "narrative_cache"
    __table_args__ = (
        CheckConstraint(
            "source IN ('ollama_verified', 'template_fallback')",
            name="ck_narrative_cache_source",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    input_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    lang: Mapped[str] = mapped_column(String(8), nullable=False)
    model_name: Mapped[str] = mapped_column(String(128), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(32), nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    narrative_text: Mapped[str] = mapped_column(Text, nullable=False)
    verified_numbers: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    fallback_reason: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
