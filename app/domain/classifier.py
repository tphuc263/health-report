from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from datetime import date
import math
import re

from app.domain.models import (
    BIOMARKER_LABELS_EN,
    BIOMARKER_LABELS_VI,
    BiomarkerKey,
    EvaluationReason,
    RawLabRow,
    RecordEvaluation,
    RecordStatus,
    STANDARD_UNITS,
    StandardizedBiomarkers,
)
from app.domain.phenoage import calculate_chronological_age, calculate_phenoage
from app.domain.rules import PLAUSIBLE_RANGES, evaluate_clinical_flags
from app.domain.units import UnsupportedUnitError, convert_to_standard_unit

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Biomarkers paired with their optional unit column name on RawLabRow
_BIOMARKER_SPECS: tuple[tuple[BiomarkerKey, str, str | None], ...] = (
    (BiomarkerKey.ALBUMIN, "albumin", "albumin_unit"),
    (BiomarkerKey.CREATININE, "creatinine", "creatinine_unit"),
    (BiomarkerKey.GLUCOSE, "glucose", "glucose_unit"),
    (BiomarkerKey.CRP, "crp", "crp_unit"),
    (BiomarkerKey.LYMPH_PCT, "lymph_pct", None),
    (BiomarkerKey.MCV_FL, "mcv_fl", None),
    (BiomarkerKey.RDW_PCT, "rdw_pct", None),
    (BiomarkerKey.ALP_U_L, "alp_u_l", None),
    (BiomarkerKey.WBC_10E3_UL, "wbc_10e3_ul", None),
)

_MAX_PLAUSIBLE_AGE = 120.0


def _parse_iso_date(raw_value: str) -> date | None:
    if not _ISO_DATE_RE.match(raw_value):
        return None
    try:
        return date.fromisoformat(raw_value)
    except ValueError:
        return None


def _parse_strict_float(raw_value: str) -> float | None:
    try:
        value = float(raw_value)
    except ValueError:
        return None
    if not math.isfinite(value):
        return None
    return value


def _detect_duplicate_conflicts(rows: Sequence[RawLabRow]) -> dict[int, EvaluationReason]:
    """Identify rows sharing the same (client_code, sample_date) within a batch."""
    grouped: dict[tuple[str, str], list[RawLabRow]] = defaultdict(list)
    for row in rows:
        if row.client_code and row.sample_date:
            key = (row.client_code.upper(), row.sample_date)
            grouped[key].append(row)

    duplicate_reasons: dict[int, EvaluationReason] = {}
    for (_, sample_date), group in grouped.items():
        if len(group) < 2:
            continue

        row_nums = ", ".join(str(r.row_number) for r in group)
        diff_vi: list[str] = []
        diff_en: list[str] = []

        for key, value_attr, unit_attr in _BIOMARKER_SPECS:
            distinct_vi: list[str] = []
            distinct_en: list[str] = []
            for r in group:
                raw_v = getattr(r, value_attr)
                raw_u = getattr(r, unit_attr) if unit_attr else ""
                if raw_v:
                    val_vi = f"{raw_v} {raw_u}".strip()
                    val_en = val_vi
                else:
                    val_vi = "(trống)"
                    val_en = "(empty)"
                if val_vi not in distinct_vi:
                    distinct_vi.append(val_vi)
                if val_en not in distinct_en:
                    distinct_en.append(val_en)
            if len(distinct_vi) > 1:
                diff_vi.append(f"{BIOMARKER_LABELS_VI[key]}: {' vs '.join(distinct_vi)}")
                diff_en.append(f"{BIOMARKER_LABELS_EN[key]}: {' vs '.join(distinct_en)}")

        if diff_vi:
            reason = EvaluationReason(
                code="duplicate_conflicting_record",
                message_vi=(
                    f"Trùng mã khách và ngày lấy mẫu ({sample_date}) ở các dòng {row_nums} "
                    f"với giá trị khác nhau ({'; '.join(diff_vi)})"
                ),
                message_en=(
                    f"Duplicate client and sample date ({sample_date}) on rows {row_nums} "
                    f"with conflicting values ({'; '.join(diff_en)})"
                ),
            )
        else:
            reason = EvaluationReason(
                code="duplicate_record",
                message_vi=(
                    f"Trùng lặp bản ghi cùng mã khách và ngày lấy mẫu ({sample_date}) "
                    f"ở các dòng {row_nums}"
                ),
                message_en=(
                    f"Duplicate record for the same client and sample date ({sample_date}) "
                    f"on rows {row_nums}"
                ),
            )

        for r in group:
            duplicate_reasons[r.row_number] = reason

    return duplicate_reasons


def evaluate_batch(rows: Sequence[RawLabRow]) -> list[RecordEvaluation]:
    """Evaluate every row in a CSV batch into READY, MISSING_DATA, or NEEDS_REVIEW.

    Follows the principle: never fabricate or silently auto-correct patient data.
    When any integrity/plausibility/unit/duplicate issue is present, the record
    is classified as NEEDS_REVIEW (and biological age is NOT computed).
    """
    duplicate_map = _detect_duplicate_conflicts(rows)
    evaluations: list[RecordEvaluation] = []

    for row in rows:
        review_reasons: list[EvaluationReason] = []
        missing_reasons: list[EvaluationReason] = []

        if row.row_number in duplicate_map:
            review_reasons.append(duplicate_map[row.row_number])

        # 1. Validate client_code
        if not row.client_code:
            missing_reasons.append(
                EvaluationReason(
                    code="missing_client_code",
                    message_vi="Thiếu mã khách (client_code)",
                    message_en="Missing client code (client_code)",
                )
            )

        # 2. Validate dob & sample_date
        parsed_dob: date | None = None
        if not row.dob:
            missing_reasons.append(
                EvaluationReason(
                    code="missing_dob",
                    message_vi="Thiếu ngày sinh (dob)",
                    message_en="Missing date of birth (dob)",
                )
            )
        else:
            parsed_dob = _parse_iso_date(row.dob)
            if parsed_dob is None:
                review_reasons.append(
                    EvaluationReason(
                        code="invalid_dob",
                        message_vi=f'Ngày sinh không đúng định dạng YYYY-MM-DD ("{row.dob}")',
                        message_en=f'Invalid date of birth format, expected YYYY-MM-DD ("{row.dob}")',
                    )
                )

        parsed_sample_date: date | None = None
        if not row.sample_date:
            missing_reasons.append(
                EvaluationReason(
                    code="missing_sample_date",
                    message_vi="Thiếu ngày lấy mẫu (sample_date)",
                    message_en="Missing sample date (sample_date)",
                )
            )
        else:
            parsed_sample_date = _parse_iso_date(row.sample_date)
            if parsed_sample_date is None:
                review_reasons.append(
                    EvaluationReason(
                        code="invalid_sample_date",
                        message_vi=f'Ngày lấy mẫu không đúng định dạng YYYY-MM-DD ("{row.sample_date}")',
                        message_en=f'Invalid sample date format, expected YYYY-MM-DD ("{row.sample_date}")',
                    )
                )

        chronological_age: float | None = None
        if parsed_dob is not None and parsed_sample_date is not None:
            chronological_age = calculate_chronological_age(parsed_dob, parsed_sample_date)
            if chronological_age <= 0 or chronological_age > _MAX_PLAUSIBLE_AGE:
                review_reasons.append(
                    EvaluationReason(
                        code="implausible_age",
                        message_vi=(
                            f"Tuổi tính từ ngày sinh ({row.dob}) và ngày lấy mẫu ({row.sample_date}) "
                            f"không hợp lý ({chronological_age:.2f} tuổi)"
                        ),
                        message_en=(
                            f"Calculated age from dob ({row.dob}) and sample_date ({row.sample_date}) "
                            f"is implausible ({chronological_age:.2f} years)"
                        ),
                    )
                )

        # 3. Validate, convert, and range-check all 9 biomarkers
        converted_values: dict[BiomarkerKey, float] = {}
        for key, value_attr, unit_attr in _BIOMARKER_SPECS:
            raw_val = getattr(row, value_attr)
            raw_unit = getattr(row, unit_attr) if unit_attr else ""
            label_vi = BIOMARKER_LABELS_VI[key]
            label_en = BIOMARKER_LABELS_EN[key]

            if not raw_val:
                missing_reasons.append(
                    EvaluationReason(
                        code=f"missing_{key.value}",
                        message_vi=f"Thiếu {label_vi} ({value_attr})",
                        message_en=f"Missing {label_en} ({value_attr})",
                    )
                )
                continue

            numeric_val = _parse_strict_float(raw_val)
            if numeric_val is None:
                review_reasons.append(
                    EvaluationReason(
                        code=f"non_numeric_{key.value}",
                        message_vi=(
                            f'{label_vi} có giá trị không phải số hợp lệ ("{raw_val}"), '
                            "không tự suy diễn để tính tuổi sinh học"
                        ),
                        message_en=(
                            f'{label_en} has a non-numeric value ("{raw_val}"), '
                            "not imputed for biological age calculation"
                        ),
                    )
                )
                continue

            if unit_attr is not None:
                if not raw_unit:
                    missing_reasons.append(
                        EvaluationReason(
                            code=f"missing_{unit_attr}",
                            message_vi=f"Thiếu đơn vị của {label_vi} ({unit_attr})",
                            message_en=f"Missing unit for {label_en} ({unit_attr})",
                        )
                    )
                    continue
                try:
                    std_val = convert_to_standard_unit(key, numeric_val, raw_unit)
                except UnsupportedUnitError:
                    review_reasons.append(
                        EvaluationReason(
                            code=f"unsupported_unit_{key.value}",
                            message_vi=(
                                f'Đơn vị không được hỗ trợ cho {label_vi}: "{raw_unit}"'
                            ),
                            message_en=(
                                f'Unsupported unit for {label_en}: "{raw_unit}"'
                            ),
                        )
                    )
                    continue
            else:
                std_val = numeric_val

            converted_values[key] = std_val

            # Check plausible range immediately on every successfully converted biomarker
            low, high = PLAUSIBLE_RANGES[key]
            if std_val < low or std_val > high:
                std_unit = STANDARD_UNITS[key]
                review_reasons.append(
                    EvaluationReason(
                        code=f"out_of_range_{key.value}",
                        message_vi=(
                            f"{label_vi} = {std_val:g} {std_unit} nằm ngoài miền hợp lý "
                            f"({low:g}–{high:g} {std_unit})"
                        ),
                        message_en=(
                            f"{label_en} = {std_val:g} {std_unit} is outside the plausible range "
                            f"({low:g}–{high:g} {std_unit})"
                        ),
                    )
                )

        standardized: StandardizedBiomarkers | None = None
        if len(converted_values) == len(_BIOMARKER_SPECS):
            standardized = StandardizedBiomarkers(
                albumin=converted_values[BiomarkerKey.ALBUMIN],
                creatinine=converted_values[BiomarkerKey.CREATININE],
                glucose=converted_values[BiomarkerKey.GLUCOSE],
                crp=converted_values[BiomarkerKey.CRP],
                lymph_pct=converted_values[BiomarkerKey.LYMPH_PCT],
                mcv_fl=converted_values[BiomarkerKey.MCV_FL],
                rdw_pct=converted_values[BiomarkerKey.RDW_PCT],
                alp_u_l=converted_values[BiomarkerKey.ALP_U_L],
                wbc_10e3_ul=converted_values[BiomarkerKey.WBC_10E3_UL],
            )

        partial_std = tuple(converted_values.items())

        # 4. Final classification (NEEDS_REVIEW takes priority over MISSING_DATA)
        if review_reasons:
            evaluations.append(
                RecordEvaluation(
                    row=row,
                    status=RecordStatus.NEEDS_REVIEW,
                    reasons=tuple(review_reasons + missing_reasons),
                    parsed_dob=parsed_dob,
                    parsed_sample_date=parsed_sample_date,
                    standardized=standardized,
                    phenoage=None,
                    flags=(),
                    partial_standardized=partial_std,
                )
            )
        elif missing_reasons:
            evaluations.append(
                RecordEvaluation(
                    row=row,
                    status=RecordStatus.MISSING_DATA,
                    reasons=tuple(missing_reasons),
                    parsed_dob=parsed_dob,
                    parsed_sample_date=parsed_sample_date,
                    standardized=standardized,
                    phenoage=None,
                    flags=(),
                    partial_standardized=partial_std,
                )
            )
        else:
            assert standardized is not None
            assert chronological_age is not None
            phenoage = calculate_phenoage(standardized, chronological_age)
            flags = tuple(evaluate_clinical_flags(standardized))
            evaluations.append(
                RecordEvaluation(
                    row=row,
                    status=RecordStatus.READY,
                    reasons=(),
                    parsed_dob=parsed_dob,
                    parsed_sample_date=parsed_sample_date,
                    standardized=standardized,
                    phenoage=phenoage,
                    flags=flags,
                    partial_standardized=partial_std,
                )
            )

    return evaluations
