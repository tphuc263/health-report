from __future__ import annotations

import pytest

from app.domain.classifier import evaluate_batch
from app.domain.csv_ingestion import InvalidCSVError, parse_lab_csv
from app.domain.models import RecordStatus

LAB_BATCH_CSV = """\
client_code,full_name,phone,dob,sex,sample_date,albumin,albumin_unit,creatinine,creatinine_unit,glucose,glucose_unit,crp,crp_unit,lymph_pct,mcv_fl,rdw_pct,alp_u_l,wbc_10e3_ul
BGT-001,Trần Thị Mẫu,+84-000-000-001,1968-04-12,F,2026-11-20,44,g/L,70,umol/L,5.2,mmol/L,1.2,mg/L,32,90,12.8,70,5.8
BGT-002,Nguyễn Văn Thử,+84-000-000-002,1959-09-30,M,2026-11-21,4.1,g/dL,1.1,mg/dL,112,mg/dL,3.5,mg/L,25,93,13.9,88,7.1
BGT-003,Lê Thị Ví Dụ,+84-000-000-003,1972-01-05,F,2026-11-22,46,g/L,62,umol/L,4.9,mmol/L,0.4,mg/dL,35,88,12.4,61,5.1
BGT-004,Phạm Văn Giả,+84-000-000-004,1955-06-18,M,2026-11-22,39,g/L,115,umol/L,7.8,mmol/L,8.0,mg/L,20,96,14.6,104,8.4
BGT-005,Hoàng Thị Mô Phỏng,+84-000-000-005,1963-02-28,F,2026-11-23,43,g/L,68,umol/L,5.0,mmol/L,<0.2,mg/L,30,91,13.0,66,6.0
BGT-006,Đỗ Văn Hư Cấu,+84-000-000-006,1961-12-01,M,2026-11-23,42,g/L,88,umol/L,5.6,mmol/L,2.1,mg/L,28,92,,79,6.6
BGT-007,Vũ Thị Thí Điểm,+84-000-000-007,1966-07-15,F,2026-11-24,45,g/L,64,umol/L,52,mmol/L,1.0,mg/L,33,89,12.9,58,5.4
BGT-002,Nguyễn Văn Thử,+84-000-000-002,1959-09-30,M,2026-11-21,4.1,g/dL,1.1,mg/dL,118,mg/dL,3.5,mg/L,25,93,13.9,88,7.1
"""

HEADER = LAB_BATCH_CSV.splitlines()[0]


class TestCSVIngestionValidation:
    def test_empty_file_raises(self) -> None:
        with pytest.raises(InvalidCSVError) as exc_info:
            parse_lab_csv(b"   \n")
        assert exc_info.value.code == "empty_file"

    def test_invalid_utf8_raises(self) -> None:
        with pytest.raises(InvalidCSVError) as exc_info:
            parse_lab_csv(b"\xff\xfe\x00\x00")
        assert exc_info.value.code == "invalid_encoding"

    def test_missing_required_columns_raises(self) -> None:
        bad_csv = "client_code,full_name,glucose\nBGT-001,Test,5.2\n"
        with pytest.raises(InvalidCSVError) as exc_info:
            parse_lab_csv(bad_csv)
        assert exc_info.value.code == "missing_columns"
        assert "albumin" in exc_info.value.missing_columns
        assert "rdw_pct" in exc_info.value.missing_columns

    def test_header_only_raises_no_rows(self) -> None:
        with pytest.raises(InvalidCSVError) as exc_info:
            parse_lab_csv(HEADER + "\n\n")
        assert exc_info.value.code == "no_rows"

    def test_utf8_bom_and_header_whitespace_are_accepted(self) -> None:
        bom_csv = ("\ufeff " + LAB_BATCH_CSV).encode("utf-8")
        rows = parse_lab_csv(bom_csv)
        assert len(rows) == 8
        assert rows[0].client_code == "BGT-001"
        assert rows[0].row_number == 2


class TestLabBatchClassification:
    def test_official_lab_batch_csv_all_eight_rows(self) -> None:
        rows = parse_lab_csv(LAB_BATCH_CSV)
        results = evaluate_batch(rows)
        assert len(results) == 8

        # Row 2: BGT-001 -> READY (58.61 / 48.4, 0 flags)
        r0 = results[0]
        assert r0.row.client_code == "BGT-001"
        assert r0.status == RecordStatus.READY
        assert r0.phenoage is not None
        assert round(r0.phenoage.chronological_age, 2) == 58.61
        assert round(r0.phenoage.biological_age, 1) == 48.4
        assert r0.flags == ()

        # Row 3 & Row 9: BGT-002 -> BOTH NEEDS_REVIEW due to duplicate conflicting glucose
        for dup in (results[1], results[7]):
            assert dup.row.client_code == "BGT-002"
            assert dup.status == RecordStatus.NEEDS_REVIEW
            assert dup.phenoage is None
            assert dup.flags == ()
            assert any(reason.code == "duplicate_conflicting_record" for reason in dup.reasons)
            assert any("112 mg/dL vs 118 mg/dL" in reason.message_vi for reason in dup.reasons)

        # Row 4: BGT-003 -> READY, CRP 0.4 mg/dL -> 4.0 mg/L, 0 flags
        r2 = results[2]
        assert r2.row.client_code == "BGT-003"
        assert r2.status == RecordStatus.READY
        assert r2.standardized is not None
        assert r2.standardized.crp == pytest.approx(4.0)
        assert r2.phenoage is not None
        assert r2.flags == ()

        # Row 5: BGT-004 -> READY, 3 flags (high_glucose, elevated_crp, high_rdw)
        r3 = results[3]
        assert r3.row.client_code == "BGT-004"
        assert r3.status == RecordStatus.READY
        assert r3.phenoage is not None
        assert [f.code for f in r3.flags] == ["high_glucose", "elevated_crp", "high_rdw"]

        # Row 6: BGT-005 -> NEEDS_REVIEW (crp = <0.2)
        r4 = results[4]
        assert r4.row.client_code == "BGT-005"
        assert r4.status == RecordStatus.NEEDS_REVIEW
        assert r4.phenoage is None
        assert any(reason.code == "non_numeric_crp" for reason in r4.reasons)
        assert any("<0.2" in reason.message_vi for reason in r4.reasons)

        # Row 7: BGT-006 -> MISSING_DATA (missing rdw_pct)
        r5 = results[5]
        assert r5.row.client_code == "BGT-006"
        assert r5.status == RecordStatus.MISSING_DATA
        assert r5.phenoage is None
        assert [reason.code for reason in r5.reasons] == ["missing_rdw_pct"]

        # Row 8: BGT-007 -> NEEDS_REVIEW (glucose = 52 mmol/L out of range)
        r6 = results[6]
        assert r6.row.client_code == "BGT-007"
        assert r6.status == RecordStatus.NEEDS_REVIEW
        assert r6.phenoage is None
        assert any(reason.code == "out_of_range_glucose" for reason in r6.reasons)


class TestHiddenBatchEdgeCases:
    def test_same_client_different_sample_dates_are_both_ready(self) -> None:
        csv_text = "\n".join(
            [
                HEADER,
                "BGT-100,Khách A,+84-000,1965-05-01,F,2026-10-01,44,g/L,70,µmol/L,5.2,mmol/L,1.2,mg/L,32,90,12.8,70,5.8",
                "BGT-100,Khách A,+84-000,1965-05-01,F,2026-11-15,43,g/L,72,umol/L,5.4,mmol/L,1.5,mg/L,31,90,12.9,72,6.0",
            ]
        )
        results = evaluate_batch(parse_lab_csv(csv_text))
        assert [r.status for r in results] == [RecordStatus.READY, RecordStatus.READY]

    def test_identical_duplicate_rows_still_flagged_for_review(self) -> None:
        row = "BGT-101,Khách B,+84-000,1965-05-01,F,2026-10-01,44,g/L,70,umol/L,5.2,mmol/L,1.2,mg/L,32,90,12.8,70,5.8"
        results = evaluate_batch(parse_lab_csv(f"{HEADER}\n{row}\n{row}\n"))
        assert [r.status for r in results] == [RecordStatus.NEEDS_REVIEW, RecordStatus.NEEDS_REVIEW]
        assert all(
            any(reason.code == "duplicate_record" for reason in r.reasons) for r in results
        )

    def test_unsupported_unit_routes_to_needs_review(self) -> None:
        csv_text = "\n".join(
            [
                HEADER,
                "BGT-102,Khách C,+84-000,1965-05-01,M,2026-10-01,44,g/mL,70,umol/L,5.2,mmol/L,1.2,mg/L,32,90,12.8,70,5.8",
            ]
        )
        result = evaluate_batch(parse_lab_csv(csv_text))[0]
        assert result.status == RecordStatus.NEEDS_REVIEW
        assert any(r.code == "unsupported_unit_albumin" for r in result.reasons)

    def test_sample_date_before_dob_routes_to_needs_review(self) -> None:
        csv_text = "\n".join(
            [
                HEADER,
                "BGT-103,Khách D,+84-000,2027-01-01,M,2026-10-01,44,g/L,70,umol/L,5.2,mmol/L,1.2,mg/L,32,90,12.8,70,5.8",
            ]
        )
        result = evaluate_batch(parse_lab_csv(csv_text))[0]
        assert result.status == RecordStatus.NEEDS_REVIEW
        assert any(r.code == "implausible_age" for r in result.reasons)

    def test_mixed_missing_and_out_of_range_prioritizes_needs_review(self) -> None:
        # Missing rdw_pct AND glucose = 52 mmol/L out of range -> NEEDS_REVIEW with both reasons
        csv_text = "\n".join(
            [
                HEADER,
                "BGT-104,Khách E,+84-000,1965-05-01,F,2026-10-01,44,g/L,70,umol/L,52,mmol/L,1.2,mg/L,32,90,,70,5.8",
            ]
        )
        result = evaluate_batch(parse_lab_csv(csv_text))[0]
        assert result.status == RecordStatus.NEEDS_REVIEW
        codes = {r.code for r in result.reasons}
        assert "out_of_range_glucose" in codes
        assert "missing_rdw_pct" in codes

    def test_mixed_case_and_whitespace_units_succeed(self) -> None:
        csv_text = "\n".join(
            [
                HEADER,
                "BGT-105,Khách F,+84-000,1965-05-01,F,2026-10-01,4.4, G/DL ,0.8, MG/DL ,95, MG/DL ,0.2, MG/DL ,32,90,12.8,70,5.8",
            ]
        )
        result = evaluate_batch(parse_lab_csv(csv_text))[0]
        assert result.status == RecordStatus.READY
        assert result.standardized is not None
        assert result.standardized.albumin == pytest.approx(44.0)
        assert result.standardized.crp == pytest.approx(2.0)

    def test_duplicate_with_blank_value_keeps_vi_and_en_messages_clean(self) -> None:
        csv_text = "\n".join(
            [
                HEADER,
                "BGT-106,Khách G,+84-000,1965-05-01,F,2026-10-01,44,g/L,70,umol/L,5.2,mmol/L,1.2,mg/L,32,90,12.8,70,5.8",
                "BGT-106,Khách G,+84-000,1965-05-01,F,2026-10-01,44,g/L,70,umol/L,5.2,mmol/L,1.2,mg/L,32,90,,70,5.8",
            ]
        )
        results = evaluate_batch(parse_lab_csv(csv_text))
        assert all(r.status == RecordStatus.NEEDS_REVIEW for r in results)
        dup_reason = next(
            r for r in results[0].reasons if r.code == "duplicate_conflicting_record"
        )
        assert "(trống)" in dup_reason.message_vi
        assert "(empty)" in dup_reason.message_en
        assert "(trống)" not in dup_reason.message_en
