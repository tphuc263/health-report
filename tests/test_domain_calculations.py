from __future__ import annotations

from datetime import date
import pytest

from app.domain.models import BiomarkerKey, StandardizedBiomarkers
from app.domain.phenoage import calculate_chronological_age, calculate_phenoage
from app.domain.rules import (
    PLAUSIBLE_RANGES,
    evaluate_clinical_flags,
    validate_plausible_ranges,
)
from app.domain.units import UnsupportedUnitError, convert_to_standard_unit, normalize_unit


class TestUnitConversion:
    def test_normalize_unit_handles_case_whitespace_and_micro_symbols(self) -> None:
        assert normalize_unit("  g/L ") == "g/l"
        assert normalize_unit("G/DL") == "g/dl"
        assert normalize_unit("umol/L") == "umol/l"
        assert normalize_unit("µmol/L") == "umol/l"  # U+00B5 micro sign
        assert normalize_unit("μmol/L") == "umol/l"  # U+03BC Greek mu

    @pytest.mark.parametrize(
        ("biomarker", "value", "raw_unit", "expected"),
        [
            (BiomarkerKey.ALBUMIN, 44.0, "g/L", 44.0),
            (BiomarkerKey.ALBUMIN, 4.1, " g/dL ", 41.0),
            (BiomarkerKey.CREATININE, 70.0, "umol/L", 70.0),
            (BiomarkerKey.CREATININE, 70.0, "µmol/L", 70.0),
            (BiomarkerKey.CREATININE, 1.1, "MG/DL", 1.1 * 88.42),
            (BiomarkerKey.GLUCOSE, 5.2, "mmol/L", 5.2),
            (BiomarkerKey.GLUCOSE, 112.0, "mg/dL", 112.0 / 18.016),
            (BiomarkerKey.CRP, 1.2, "mg/L", 1.2),
            (BiomarkerKey.CRP, 0.4, "mg/dL", 4.0),
        ],
    )
    def test_valid_conversions(
        self,
        biomarker: BiomarkerKey,
        value: float,
        raw_unit: str,
        expected: float,
    ) -> None:
        assert convert_to_standard_unit(biomarker, value, raw_unit) == pytest.approx(
            expected, rel=1e-9
        )

    @pytest.mark.parametrize(
        ("biomarker", "bad_unit"),
        [
            (BiomarkerKey.ALBUMIN, "mg/L"),
            (BiomarkerKey.CREATININE, "mmol/L"),
            (BiomarkerKey.GLUCOSE, "g/L"),
            (BiomarkerKey.CRP, "ug/mL"),
            (BiomarkerKey.CRP, ""),
        ],
    )
    def test_unsupported_unit_raises(self, biomarker: BiomarkerKey, bad_unit: str) -> None:
        with pytest.raises(UnsupportedUnitError):
            convert_to_standard_unit(biomarker, 10.0, bad_unit)


class TestPhenoAgeCalculation:
    def test_bgt_001_matches_spec_reference(self) -> None:
        # BGT-001: dob=1968-04-12, sample_date=2026-11-20
        # Spec check: age = 58.61, biological_age = 48.4
        age = calculate_chronological_age(date(1968, 4, 12), date(2026, 11, 20))
        assert round(age, 2) == 58.61

        biomarkers = StandardizedBiomarkers(
            albumin=44.0,
            creatinine=70.0,
            glucose=5.2,
            crp=1.2,
            lymph_pct=32.0,
            mcv_fl=90.0,
            rdw_pct=12.8,
            alp_u_l=70.0,
            wbc_10e3_ul=5.8,
        )
        result = calculate_phenoage(biomarkers, age)
        assert round(result.biological_age, 1) == 48.4
        assert result.age_delta == pytest.approx(result.biological_age - age, rel=1e-12)

    def test_bgt_002_row_112_matches_spec_reference(self) -> None:
        # BGT-002 (glucose=112 mg/dL): dob=1959-09-30, sample_date=2026-11-21
        # Spec check: age = 67.14, biological_age = 70.4
        age = calculate_chronological_age(date(1959, 9, 30), date(2026, 11, 21))
        assert round(age, 2) == 67.14

        biomarkers = StandardizedBiomarkers(
            albumin=convert_to_standard_unit(BiomarkerKey.ALBUMIN, 4.1, "g/dL"),
            creatinine=convert_to_standard_unit(BiomarkerKey.CREATININE, 1.1, "mg/dL"),
            glucose=convert_to_standard_unit(BiomarkerKey.GLUCOSE, 112.0, "mg/dL"),
            crp=convert_to_standard_unit(BiomarkerKey.CRP, 3.5, "mg/L"),
            lymph_pct=25.0,
            mcv_fl=93.0,
            rdw_pct=13.9,
            alp_u_l=88.0,
            wbc_10e3_ul=7.1,
        )
        result = calculate_phenoage(biomarkers, age)
        assert round(result.biological_age, 1) == 70.4

    def test_bgt_003_and_bgt_004_produce_valid_finite_results(self) -> None:
        # BGT-003 (CRP 0.4 mg/dL -> 4.0 mg/L)
        age_003 = calculate_chronological_age(date(1972, 1, 5), date(2026, 11, 22))
        bio_003 = StandardizedBiomarkers(
            albumin=46.0,
            creatinine=62.0,
            glucose=4.9,
            crp=convert_to_standard_unit(BiomarkerKey.CRP, 0.4, "mg/dL"),
            lymph_pct=35.0,
            mcv_fl=88.0,
            rdw_pct=12.4,
            alp_u_l=61.0,
            wbc_10e3_ul=5.1,
        )
        res_003 = calculate_phenoage(bio_003, age_003)
        assert res_003.biological_age < age_003

        # BGT-004 (elevated glucose, crp, rdw -> older biological age)
        age_004 = calculate_chronological_age(date(1955, 6, 18), date(2026, 11, 22))
        bio_004 = StandardizedBiomarkers(
            albumin=39.0,
            creatinine=115.0,
            glucose=7.8,
            crp=8.0,
            lymph_pct=20.0,
            mcv_fl=96.0,
            rdw_pct=14.6,
            alp_u_l=104.0,
            wbc_10e3_ul=8.4,
        )
        res_004 = calculate_phenoage(bio_004, age_004)
        assert res_004.biological_age > age_004

    def test_non_positive_crp_raises_value_error(self) -> None:
        bio = StandardizedBiomarkers(44, 70, 5.2, 0.0, 32, 90, 12.8, 70, 5.8)
        with pytest.raises(ValueError, match="CRP"):
            calculate_phenoage(bio, 58.6)


class TestPlausibleRangesAndFlags:
    def _baseline(self, **overrides: float) -> StandardizedBiomarkers:
        defaults = {
            "albumin": 44.0,
            "creatinine": 70.0,
            "glucose": 5.2,
            "crp": 1.2,
            "lymph_pct": 32.0,
            "mcv_fl": 90.0,
            "rdw_pct": 12.8,
            "alp_u_l": 70.0,
            "wbc_10e3_ul": 5.8,
        }
        defaults.update(overrides)
        return StandardizedBiomarkers(**defaults)

    def test_exact_boundary_values_are_plausible(self) -> None:
        low_bio = StandardizedBiomarkers(
            **{key.value: bounds[0] for key, bounds in PLAUSIBLE_RANGES.items()}
        )
        high_bio = StandardizedBiomarkers(
            **{key.value: bounds[1] for key, bounds in PLAUSIBLE_RANGES.items()}
        )
        assert validate_plausible_ranges(low_bio) == []
        assert validate_plausible_ranges(high_bio) == []

    def test_out_of_range_values_are_detected(self) -> None:
        bio = self._baseline(glucose=52.0, crp=0.05)
        violations = validate_plausible_ranges(bio)
        assert {v.biomarker for v in violations} == {BiomarkerKey.GLUCOSE, BiomarkerKey.CRP}

    def test_clinical_flag_boundaries(self) -> None:
        # Exactly at non-triggering thresholds -> 0 flags
        # Albumin < 35 (35.0 does not trigger)
        # Glucose >= 7.0 (6.99 does not trigger)
        # CRP > 5 (5.0 does not trigger)
        # RDW >= 14.5 (14.49 does not trigger)
        no_flags = evaluate_clinical_flags(
            self._baseline(albumin=35.0, glucose=6.99, crp=5.0, rdw_pct=14.49)
        )
        assert no_flags == []

        # Exactly at triggering thresholds -> all 4 flags
        all_flags = evaluate_clinical_flags(
            self._baseline(albumin=34.99, glucose=7.0, crp=5.01, rdw_pct=14.5)
        )
        assert [f.code for f in all_flags] == [
            "low_albumin",
            "high_glucose",
            "elevated_crp",
            "high_rdw",
        ]
