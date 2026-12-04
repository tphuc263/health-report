from __future__ import annotations

from app.domain.models import (
    BiomarkerKey,
    ClinicalFlag,
    RangeViolation,
    STANDARD_UNITS,
    StandardizedBiomarkers,
)

# Plausible ranges in standardized units (Section 4.4, inclusive bounds).
PLAUSIBLE_RANGES: dict[BiomarkerKey, tuple[float, float]] = {
    BiomarkerKey.ALBUMIN: (20.0, 60.0),
    BiomarkerKey.CREATININE: (20.0, 1000.0),
    BiomarkerKey.GLUCOSE: (2.0, 30.0),
    BiomarkerKey.CRP: (0.1, 300.0),
    BiomarkerKey.LYMPH_PCT: (1.0, 80.0),
    BiomarkerKey.MCV_FL: (50.0, 130.0),
    BiomarkerKey.RDW_PCT: (9.0, 30.0),
    BiomarkerKey.ALP_U_L: (10.0, 1000.0),
    BiomarkerKey.WBC_10E3_UL: (1.0, 50.0),
}


def validate_plausible_ranges(biomarkers: StandardizedBiomarkers) -> list[RangeViolation]:
    """Return all biomarkers whose standardized values fall outside plausible bounds."""
    violations: list[RangeViolation] = []
    for key, value in biomarkers.as_dict().items():
        low, high = PLAUSIBLE_RANGES[key]
        if value < low or value > high:
            violations.append(
                RangeViolation(
                    biomarker=key,
                    value=value,
                    unit=STANDARD_UNITS[key],
                    min_value=low,
                    max_value=high,
                )
            )
    return violations


def evaluate_clinical_flags(biomarkers: StandardizedBiomarkers) -> list[ClinicalFlag]:
    """Evaluate the 4 'Things to discuss with your doctor' flags (Section 4.4)."""
    flags: list[ClinicalFlag] = []

    if biomarkers.albumin < 35.0:
        flags.append(
            ClinicalFlag(
                code="low_albumin",
                biomarker=BiomarkerKey.ALBUMIN,
                value=biomarkers.albumin,
                unit=STANDARD_UNITS[BiomarkerKey.ALBUMIN],
                message_vi="Albumin thấp, nên trao đổi với bác sĩ",
                message_en="Low albumin; consider discussing this with your doctor",
            )
        )

    if biomarkers.glucose >= 7.0:
        flags.append(
            ClinicalFlag(
                code="high_glucose",
                biomarker=BiomarkerKey.GLUCOSE,
                value=biomarkers.glucose,
                unit=STANDARD_UNITS[BiomarkerKey.GLUCOSE],
                message_vi="Đường huyết cao, nên trao đổi với bác sĩ điều trị",
                message_en="Elevated fasting glucose; consider discussing this with your treating doctor",
            )
        )

    if biomarkers.crp > 5.0:
        flags.append(
            ClinicalFlag(
                code="elevated_crp",
                biomarker=BiomarkerKey.CRP,
                value=biomarkers.crp,
                unit=STANDARD_UNITS[BiomarkerKey.CRP],
                message_vi="Chỉ số viêm tăng, nên đo lại sau 2–4 tuần",
                message_en="Elevated inflammation marker (CRP); consider retesting in 2–4 weeks",
            )
        )

    if biomarkers.rdw_pct >= 14.5:
        flags.append(
            ClinicalFlag(
                code="high_rdw",
                biomarker=BiomarkerKey.RDW_PCT,
                value=biomarkers.rdw_pct,
                unit=STANDARD_UNITS[BiomarkerKey.RDW_PCT],
                message_vi="Bác sĩ nên xem lại công thức máu",
                message_en="Your doctor may want to review your complete blood count",
            )
        )

    return flags
