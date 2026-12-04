from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.logging import log_safe_event
from app.db.models import LabBatch, LabRecord
from app.domain.classifier import evaluate_batch
from app.domain.csv_ingestion import parse_lab_csv
from app.domain.models import BiomarkerKey, RawLabRow, RecordEvaluation, RecordStatus

logger = logging.getLogger(__name__)


def _serialize_raw_biomarkers(row: RawLabRow) -> dict[str, dict[str, str]]:
    return {
        BiomarkerKey.ALBUMIN.value: {"value": row.albumin, "unit": row.albumin_unit},
        BiomarkerKey.CREATININE.value: {"value": row.creatinine, "unit": row.creatinine_unit},
        BiomarkerKey.GLUCOSE.value: {"value": row.glucose, "unit": row.glucose_unit},
        BiomarkerKey.CRP.value: {"value": row.crp, "unit": row.crp_unit},
        BiomarkerKey.LYMPH_PCT.value: {"value": row.lymph_pct, "unit": "%"},
        BiomarkerKey.MCV_FL.value: {"value": row.mcv_fl, "unit": "fL"},
        BiomarkerKey.RDW_PCT.value: {"value": row.rdw_pct, "unit": "%"},
        BiomarkerKey.ALP_U_L.value: {"value": row.alp_u_l, "unit": "U/L"},
        BiomarkerKey.WBC_10E3_UL.value: {"value": row.wbc_10e3_ul, "unit": "10³/µL"},
    }


def _to_orm_record(evaluation: RecordEvaluation) -> LabRecord:
    row = evaluation.row
    standardized_dict: dict[str, float] | None = None
    if evaluation.standardized is not None:
        standardized_dict = {
            key.value: val for key, val in evaluation.standardized.as_dict().items()
        }
    elif evaluation.partial_standardized:
        standardized_dict = {key.value: val for key, val in evaluation.partial_standardized}

    is_ready = evaluation.status == RecordStatus.READY and evaluation.phenoage is not None

    return LabRecord(
        row_number=row.row_number,
        client_code=row.client_code,
        full_name=row.full_name,
        phone=row.phone,
        dob_raw=row.dob,
        sex=row.sex,
        sample_date_raw=row.sample_date,
        status=evaluation.status.value,
        reasons=[
            {
                "code": reason.code,
                "message_vi": reason.message_vi,
                "message_en": reason.message_en,
            }
            for reason in evaluation.reasons
        ],
        raw_biomarkers=_serialize_raw_biomarkers(row),
        standardized_biomarkers=standardized_dict,
        chronological_age=evaluation.phenoage.chronological_age if is_ready else None,
        biological_age=evaluation.phenoage.biological_age if is_ready else None,
        age_delta=evaluation.phenoage.age_delta if is_ready else None,
        flags=[
            {
                "code": flag.code,
                "biomarker": flag.biomarker.value,
                "value": flag.value,
                "unit": flag.unit,
                "message_vi": flag.message_vi,
                "message_en": flag.message_en,
            }
            for flag in evaluation.flags
        ],
        is_approved=False,
    )


def ingest_csv_batch(db: Session, filename: str, content: bytes) -> LabBatch:
    """Parse, evaluate, and persist an entire CSV batch atomically.

    Raises InvalidCSVError before touching the database if the file is invalid.
    Rolls back the transaction on any database error so partial batches are never stored.
    """
    rows = parse_lab_csv(content)
    evaluations = evaluate_batch(rows)

    ready_count = sum(1 for e in evaluations if e.status == RecordStatus.READY)
    missing_count = sum(1 for e in evaluations if e.status == RecordStatus.MISSING_DATA)
    review_count = sum(1 for e in evaluations if e.status == RecordStatus.NEEDS_REVIEW)

    safe_filename = (filename or "upload.csv").strip()[:255] or "upload.csv"

    batch = LabBatch(
        filename=safe_filename,
        total_rows=len(evaluations),
        ready_count=ready_count,
        missing_count=missing_count,
        review_count=review_count,
        records=[_to_orm_record(evaluation) for evaluation in evaluations],
    )

    try:
        db.add(batch)
        db.commit()
        db.refresh(batch)
    except Exception:
        db.rollback()
        raise

    log_safe_event(
        logger,
        "batch_ingested",
        batch_id=batch.id,
        extra={
            "total": batch.total_rows,
            "ready": batch.ready_count,
            "missing": batch.missing_count,
            "review": batch.review_count,
        },
    )
    return batch


def list_batches(db: Session, limit: int = 20) -> list[LabBatch]:
    """Return most recent uploaded batches."""
    stmt = select(LabBatch).order_by(LabBatch.id.desc()).limit(limit)
    return list(db.scalars(stmt).all())


def get_batch_with_records(db: Session, batch_id: int) -> LabBatch | None:
    """Fetch a batch along with its ordered records."""
    stmt = (
        select(LabBatch)
        .options(selectinload(LabBatch.records))
        .where(LabBatch.id == batch_id)
    )
    return db.scalars(stmt).first()


def get_record(
    db: Session,
    batch_id: int,
    record_id: int,
    client_code: str | None = None,
) -> LabRecord | None:
    """Fetch a single record strictly scoped to its batch_id (and optional client_code)."""
    stmt = select(LabRecord).where(
        LabRecord.id == record_id,
        LabRecord.batch_id == batch_id,
    )
    if client_code is not None:
        stmt = stmt.where(LabRecord.client_code == client_code)
    return db.scalars(stmt).first()
