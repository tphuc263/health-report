from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
import logging
import math

from sqlalchemy.orm import Session

from app.core.logging import log_safe_event
from app.db.models import LabRecord
from app.domain.models import (
    BIOMARKER_LABELS_EN,
    BIOMARKER_LABELS_VI,
    BiomarkerKey,
    RecordStatus,
    STANDARD_UNITS,
)
from app.domain.rules import PLAUSIBLE_RANGES
from app.services.batch_service import get_record
from app.services.i18n import (
    BIOMARKER_EXPLANATIONS,
    Lang,
    PatientReportCopy,
    REPORT_COPY,
    format_fallback_reason,
    normalize_lang,
)
from app.services.narrative_service import (
    NarrativeResult,
    SOURCE_OLLAMA_VERIFIED,
    build_fallback_result,
)

logger = logging.getLogger(__name__)

_ORDERED_BIOMARKERS: tuple[BiomarkerKey, ...] = (
    BiomarkerKey.ALBUMIN,
    BiomarkerKey.CREATININE,
    BiomarkerKey.GLUCOSE,
    BiomarkerKey.CRP,
    BiomarkerKey.LYMPH_PCT,
    BiomarkerKey.MCV_FL,
    BiomarkerKey.RDW_PCT,
    BiomarkerKey.ALP_U_L,
    BiomarkerKey.WBC_10E3_UL,
)


class RecordNotFoundError(LookupError):
    """Raised when a lab record cannot be found within the specified batch."""


class RecordNotReadyError(ValueError):
    """Raised when attempting to approve or render a patient report for a non-READY record."""


@dataclass(frozen=True)
class NarrativeView:
    text: str
    source: str
    is_ollama_verified: bool
    model_name: str
    input_hash_short: str
    verified_numbers: tuple[str, ...]
    cache_hit: bool
    is_cached_entry: bool
    fallback_reason_code: str | None
    fallback_reason_label: str | None


@dataclass(frozen=True)
class DoctorBiomarkerRow:
    key: str
    label: str
    raw_value: str
    raw_unit: str
    standard_value_display: str
    standard_unit: str
    plausible_range_display: str
    is_out_of_range: bool
    is_flagged: bool


@dataclass(frozen=True)
class DoctorView:
    lang: Lang
    record_id: int
    batch_id: int
    row_number: int
    client_code: str
    full_name: str
    dob_raw: str
    sex: str
    sample_date_raw: str
    status: RecordStatus
    status_label: str
    reasons: tuple[str, ...]
    biomarkers: tuple[DoctorBiomarkerRow, ...]
    chronological_age_display: str | None
    biological_age_display: str | None
    age_delta_display: str | None
    flags: tuple[str, ...]
    can_approve: bool
    is_approved: bool
    approved_at: datetime | None
    doctor_note: str | None
    narrative: NarrativeView | None = None


@dataclass(frozen=True)
class ReportBiomarkerRow:
    key: str
    label: str
    value_display: str
    unit: str
    explanation: str
    is_flagged: bool


@dataclass(frozen=True)
class PatientReportView:
    lang: Lang
    copy: PatientReportCopy
    record_id: int
    batch_id: int
    client_code: str
    full_name: str
    dob_raw: str
    sex: str
    sample_date_raw: str
    chronological_age_display: str
    biological_age_display: str
    age_delta_display: str
    delta_direction: str  # "younger" | "older" | "same"
    delta_summary: str
    bar_scale_max: float
    bar_chronological_pct: float
    bar_biological_pct: float
    biomarkers: tuple[ReportBiomarkerRow, ...]
    flags: tuple[str, ...]
    is_approved: bool
    can_print: bool
    approved_at: datetime | None
    narrative: NarrativeView | None = None


def format_date_display(raw_date: str, lang: Lang) -> str:
    """Format ISO YYYY-MM-DD as DD/MM/YYYY for Vietnamese display; preserve raw if invalid."""
    text = (raw_date or "").strip()
    if not text:
        return "—"
    if lang == "vi":
        try:
            return date.fromisoformat(text).strftime("%d/%m/%Y")
        except ValueError:
            return text
    return text


def format_sex_display(raw_sex: str, lang: Lang) -> str:
    """Format F/M sex code into human-friendly Vietnamese or English label."""
    code = (raw_sex or "").strip().upper()
    if lang == "vi":
        return {"F": "Nữ", "M": "Nam"}.get(code, raw_sex or "—")
    return {"F": "Female", "M": "Male"}.get(code, raw_sex or "—")


def _format_standard_value(value: float) -> str:
    """Format standardized numeric values cleanly for clinical display."""
    rounded = round(value, 2)
    if rounded.is_integer():
        return f"{rounded:.1f}" if abs(rounded) < 10 else f"{int(rounded)}"
    return f"{rounded:.2f}".rstrip("0").rstrip(".")


def approve_record(
    db: Session,
    batch_id: int,
    record_id: int,
    *,
    client_code: str | None = None,
    doctor_note: str | None = None,
) -> LabRecord:
    """Approve a READY record so its one-page patient report can be printed.

    Idempotent: if the record is already approved, preserves the original approved_at
    timestamp (only updating doctor_note if explicitly provided).
    """
    record = get_record(db, batch_id=batch_id, record_id=record_id, client_code=client_code)
    if record is None:
        raise RecordNotFoundError(
            f"Record {record_id} not found in batch {batch_id}."
        )

    if record.status != RecordStatus.READY.value:
        raise RecordNotReadyError(
            f"Record {record.client_code} has status '{record.status}' and cannot be approved."
        )

    cleaned_note = doctor_note.strip() if doctor_note is not None else None
    if cleaned_note == "":
        cleaned_note = None

    already_approved = record.is_approved
    try:
        if not already_approved:
            record.is_approved = True
            record.approved_at = datetime.now(timezone.utc)
            record.doctor_note = cleaned_note
        elif doctor_note is not None:
            record.doctor_note = cleaned_note

        db.commit()
        db.refresh(record)
    except Exception:
        db.rollback()
        raise

    log_safe_event(
        logger,
        "record_approved" if not already_approved else "record_approval_reconfirmed",
        batch_id=record.batch_id,
        record_id=record.id,
        client_code=record.client_code,
        sample_date=record.sample_date_raw,
        status=record.status,
    )
    return record


def _to_narrative_view(result: NarrativeResult, lang: Lang) -> NarrativeView:
    is_transient = (
        result.source != SOURCE_OLLAMA_VERIFIED
        and not result.cache_hit
        and result.fallback_reason in ("ollama_unavailable", "ollama_disabled")
    )
    return NarrativeView(
        text=result.text,
        source=result.source,
        is_ollama_verified=(result.source == SOURCE_OLLAMA_VERIFIED),
        model_name=result.model_name,
        input_hash_short=result.input_hash[:12],
        verified_numbers=result.verified_numbers,
        cache_hit=result.cache_hit,
        is_cached_entry=not is_transient,
        fallback_reason_code=result.fallback_reason,
        fallback_reason_label=format_fallback_reason(result.fallback_reason, lang),
    )


def build_doctor_view(
    record: LabRecord,
    lang: str | None = "vi",
    *,
    narrative: NarrativeResult | None = None,
) -> DoctorView:
    """Build a typed ViewModel for the Doctor Review screen (PhenoAge terminology allowed)."""
    resolved_lang = normalize_lang(lang)
    labels = BIOMARKER_LABELS_VI if resolved_lang == "vi" else BIOMARKER_LABELS_EN
    reason_field = "message_vi" if resolved_lang == "vi" else "message_en"
    status_enum = RecordStatus(record.status)

    flagged_keys = {flag["biomarker"] for flag in (record.flags or [])}
    std_map = record.standardized_biomarkers or {}
    raw_map = record.raw_biomarkers or {}

    biomarker_rows: list[DoctorBiomarkerRow] = []
    for key in _ORDERED_BIOMARKERS:
        raw_entry = raw_map.get(key.value, {})
        raw_val = raw_entry.get("value", "") or "—"
        raw_unit = raw_entry.get("unit", "")
        std_val = std_map.get(key.value)
        low, high = PLAUSIBLE_RANGES[key]
        is_out = std_val is not None and (std_val < low or std_val > high)

        biomarker_rows.append(
            DoctorBiomarkerRow(
                key=key.value,
                label=labels[key],
                raw_value=raw_val,
                raw_unit=raw_unit,
                standard_value_display=_format_standard_value(std_val) if std_val is not None else "—",
                standard_unit=STANDARD_UNITS[key],
                plausible_range_display=f"{low:g} – {high:g}",
                is_out_of_range=is_out,
                is_flagged=key.value in flagged_keys,
            )
        )

    is_ready = status_enum == RecordStatus.READY
    chrono_disp = (
        f"{record.chronological_age:.2f}"
        if is_ready and record.chronological_age is not None
        else None
    )
    bio_disp = (
        f"{record.biological_age:.1f}"
        if is_ready and record.biological_age is not None
        else None
    )
    delta_disp = (
        f"{record.age_delta:+.1f}"
        if is_ready and record.age_delta is not None
        else None
    )

    narrative_view: NarrativeView | None = None
    if is_ready:
        resolved_narrative = narrative or build_fallback_result(record, lang=resolved_lang)
        narrative_view = _to_narrative_view(resolved_narrative, resolved_lang)

    return DoctorView(
        lang=resolved_lang,
        record_id=record.id,
        batch_id=record.batch_id,
        row_number=record.row_number,
        client_code=record.client_code,
        full_name=record.full_name,
        dob_raw=format_date_display(record.dob_raw, resolved_lang),
        sex=format_sex_display(record.sex, resolved_lang),
        sample_date_raw=format_date_display(record.sample_date_raw, resolved_lang),
        status=status_enum,
        status_label=status_enum.label_vi if resolved_lang == "vi" else status_enum.label_en,
        reasons=tuple(r.get(reason_field, "") for r in (record.reasons or [])),
        biomarkers=tuple(biomarker_rows),
        chronological_age_display=chrono_disp,
        biological_age_display=bio_disp,
        age_delta_display=delta_disp,
        flags=tuple(f.get(reason_field, "") for f in (record.flags or [])),
        can_approve=is_ready,
        is_approved=record.is_approved,
        approved_at=record.approved_at,
        doctor_note=record.doctor_note,
        narrative=narrative_view,
    )


def build_patient_report_view(
    record: LabRecord,
    lang: str | None = "vi",
    *,
    narrative: NarrativeResult | None = None,
) -> PatientReportView:
    """Build a typed ViewModel for the one-page patient report.

    Strictly requires record.status == RecordStatus.READY (never relies on
    standardized_biomarkers alone). Enforces Section 4.5 patient-facing copy.
    """
    if (
        record.status != RecordStatus.READY.value
        or record.chronological_age is None
        or record.biological_age is None
        or record.age_delta is None
        or record.standardized_biomarkers is None
    ):
        raise RecordNotReadyError(
            f"Record {record.client_code} is not READY (status={record.status})."
        )

    resolved_lang = normalize_lang(lang)
    copy = REPORT_COPY[resolved_lang]
    labels = BIOMARKER_LABELS_VI if resolved_lang == "vi" else BIOMARKER_LABELS_EN
    explanations = BIOMARKER_EXPLANATIONS[resolved_lang]
    flag_field = "message_vi" if resolved_lang == "vi" else "message_en"
    flagged_keys = {flag["biomarker"] for flag in (record.flags or [])}

    chrono = record.chronological_age
    bio = record.biological_age
    delta = record.age_delta

    # Visual bar scale (at least 100 years, rounded up to nearest 10)
    bar_scale_max = max(100.0, math.ceil(max(chrono, bio) / 10.0) * 10.0)
    bar_chrono_pct = round(min(100.0, max(0.0, (chrono / bar_scale_max) * 100.0)), 1)
    bar_bio_pct = round(min(100.0, max(0.0, (bio / bar_scale_max) * 100.0)), 1)

    rounded_delta = round(delta, 1)
    if rounded_delta < -0.05:
        delta_direction = "younger"
        delta_summary = copy.delta_younger_note
    elif rounded_delta > 0.05:
        delta_direction = "older"
        delta_summary = copy.delta_older_note
    else:
        delta_direction = "same"
        delta_summary = copy.delta_same_note

    biomarker_rows = tuple(
        ReportBiomarkerRow(
            key=key.value,
            label=labels[key],
            value_display=_format_standard_value(record.standardized_biomarkers[key.value]),
            unit=STANDARD_UNITS[key],
            explanation=explanations[key],
            is_flagged=key.value in flagged_keys,
        )
        for key in _ORDERED_BIOMARKERS
    )

    resolved_narrative = narrative or build_fallback_result(record, lang=resolved_lang)
    narrative_view = _to_narrative_view(resolved_narrative, resolved_lang)

    return PatientReportView(
        lang=resolved_lang,
        copy=copy,
        record_id=record.id,
        batch_id=record.batch_id,
        client_code=record.client_code,
        full_name=record.full_name,
        dob_raw=format_date_display(record.dob_raw, resolved_lang),
        sex=format_sex_display(record.sex, resolved_lang),
        sample_date_raw=format_date_display(record.sample_date_raw, resolved_lang),
        chronological_age_display=f"{chrono:.1f}",
        biological_age_display=f"{bio:.1f}",
        age_delta_display=f"{delta:+.1f}",
        delta_direction=delta_direction,
        delta_summary=delta_summary,
        bar_scale_max=bar_scale_max,
        bar_chronological_pct=bar_chrono_pct,
        bar_biological_pct=bar_bio_pct,
        biomarkers=biomarker_rows,
        flags=tuple(f.get(flag_field, "") for f in (record.flags or [])),
        is_approved=record.is_approved,
        can_print=record.is_approved,
        approved_at=record.approved_at,
        narrative=narrative_view,
    )
