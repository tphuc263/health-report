from __future__ import annotations

from datetime import date
import math

from app.domain.models import PhenoAgeResult, StandardizedBiomarkers

DAYS_PER_YEAR = 365.25
_GOMPERTZ_GAMMA = 0.0076927
_GOMPERTZ_MONTHS = 120.0
_PHENOAGE_INTERCEPT = 141.50225
_PHENOAGE_LOG_SCALE = -0.00553
_PHENOAGE_DENOMINATOR = 0.090165


def calculate_chronological_age(dob: date, sample_date: date) -> float:
    """Calculate exact chronological age in years at sample_date without rounding."""
    return (sample_date - dob).days / DAYS_PER_YEAR


def calculate_phenoage(
    biomarkers: StandardizedBiomarkers,
    chronological_age: float,
) -> PhenoAgeResult:
    """Calculate PhenoAge (Levine et al., 2018) using standardized units.

    Follows Section 4.3 of the specification verbatim:
      - CRP is in mg/L and divided by 10 inside ln(crp / 10)
      - Final denominator is 0.090165
      - No intermediate rounding is applied
    """
    if biomarkers.crp <= 0:
        raise ValueError("CRP must be strictly positive to compute ln(crp / 10).")

    xb = (
        -19.9067
        - 0.0336 * biomarkers.albumin
        + 0.0095 * biomarkers.creatinine
        + 0.1953 * biomarkers.glucose
        + 0.0954 * math.log(biomarkers.crp / 10.0)
        - 0.0120 * biomarkers.lymph_pct
        + 0.0268 * biomarkers.mcv_fl
        + 0.3306 * biomarkers.rdw_pct
        + 0.00188 * biomarkers.alp_u_l
        + 0.0554 * biomarkers.wbc_10e3_ul
        + 0.0804 * chronological_age
    )

    # Algebraically: ln(1 - M) = -exp(xb) * (exp(120 * gamma) - 1) / gamma.
    # Computing log(1 - M) directly avoids floating-point underflow when M -> 1.
    log_one_minus_m = (
        -math.exp(xb) * (math.exp(_GOMPERTZ_MONTHS * _GOMPERTZ_GAMMA) - 1.0) / _GOMPERTZ_GAMMA
    )
    mortality_score = 1.0 - math.exp(log_one_minus_m)

    biological_age = (
        _PHENOAGE_INTERCEPT
        + math.log(_PHENOAGE_LOG_SCALE * log_one_minus_m) / _PHENOAGE_DENOMINATOR
    )
    age_delta = biological_age - chronological_age

    return PhenoAgeResult(
        chronological_age=chronological_age,
        biological_age=biological_age,
        age_delta=age_delta,
        xb=xb,
        mortality_score=mortality_score,
    )
