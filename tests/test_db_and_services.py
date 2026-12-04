from __future__ import annotations

from collections.abc import Generator
import logging

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.database import engine, init_db
from app.db.models import LabBatch
from app.domain.csv_ingestion import InvalidCSVError
from app.domain.models import RecordStatus
from app.services.batch_service import (
    get_batch_with_records,
    get_record,
    ingest_csv_batch,
    list_batches,
)
from app.services.doctor_service import (
    DoctorView,
    PatientReportView,
    RecordNotFoundError,
    RecordNotReadyError,
    approve_record,
    build_doctor_view,
    build_patient_report_view,
)
from tests.test_csv_classifier import LAB_BATCH_CSV

FORBIDDEN_PATIENT_TERMS = (
    "phenoage",
    "trẻ hóa",
    "đảo ngược tuổi",
    "chống lão hóa",
    "anti-aging",
)


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    """Isolated PostgreSQL session wrapped in an outer transaction + SAVEPOINT rollback.

    Commits inside services only release a savepoint; the outer transaction is
    always rolled back at teardown so real app data is never modified or deleted.
    """
    init_db()
    connection = engine.connect()
    outer_tx = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer_tx.rollback()
        connection.close()


class TestBatchIngestionAndQueries:
    def test_ingest_official_lab_batch_persists_all_records(self, db_session: Session) -> None:
        batch = ingest_csv_batch(db_session, "lab_batch.csv", LAB_BATCH_CSV.encode("utf-8"))

        assert batch.id is not None
        assert batch.filename == "lab_batch.csv"
        assert batch.uploaded_at is not None
        assert batch.total_rows == 8
        assert batch.ready_count == 3
        assert batch.missing_count == 1
        assert batch.review_count == 4

        loaded = get_batch_with_records(db_session, batch.id)
        assert loaded is not None
        assert len(loaded.records) == 8
        assert [r.client_code for r in loaded.records] == [
            "BGT-001",
            "BGT-002",
            "BGT-003",
            "BGT-004",
            "BGT-005",
            "BGT-006",
            "BGT-007",
            "BGT-002",
        ]

        batches = list_batches(db_session)
        assert any(b.id == batch.id for b in batches)

    def test_invalid_csv_persists_nothing_to_database(self, db_session: Session) -> None:
        before_count = db_session.scalar(select(func.count()).select_from(LabBatch))

        with pytest.raises(InvalidCSVError):
            ingest_csv_batch(db_session, "broken.csv", b"client_code,glucose\nBGT-001,5.2\n")

        after_count = db_session.scalar(select(func.count()).select_from(LabBatch))
        assert after_count == before_count

    def test_get_record_enforces_batch_id_and_client_code_scope(
        self, db_session: Session
    ) -> None:
        batch_a = ingest_csv_batch(db_session, "batch_a.csv", LAB_BATCH_CSV.encode("utf-8"))
        batch_b = ingest_csv_batch(db_session, "batch_b.csv", LAB_BATCH_CSV.encode("utf-8"))

        rec_a = batch_a.records[0]  # BGT-001 in batch_a
        assert get_record(db_session, batch_a.id, rec_a.id) is not None
        assert get_record(db_session, batch_a.id, rec_a.id, client_code="BGT-001") is not None

        # Wrong batch_id -> must return None (prevent cross-batch IDOR)
        assert get_record(db_session, batch_b.id, rec_a.id) is None
        # Wrong client_code -> must return None
        assert get_record(db_session, batch_a.id, rec_a.id, client_code="BGT-003") is None


class TestDoctorApprovalAndViews:
    def test_approve_ready_record_is_idempotent_and_preserves_first_timestamp(
        self, db_session: Session
    ) -> None:
        batch = ingest_csv_batch(db_session, "lab_batch.csv", LAB_BATCH_CSV.encode("utf-8"))
        bgt_001 = batch.records[0]
        assert bgt_001.is_approved is False
        assert bgt_001.approved_at is None

        approved_first = approve_record(
            db_session,
            batch.id,
            bgt_001.id,
            client_code="BGT-001",
            doctor_note="Kết quả tốt",
        )
        assert approved_first.is_approved is True
        assert approved_first.approved_at is not None
        first_ts = approved_first.approved_at

        # Second approval call must NOT overwrite approved_at
        approved_second = approve_record(
            db_session,
            batch.id,
            bgt_001.id,
            client_code="BGT-001",
        )
        assert approved_second.is_approved is True
        assert approved_second.approved_at == first_ts
        assert approved_second.doctor_note == "Kết quả tốt"

    def test_approve_missing_or_needs_review_raises_not_ready(
        self, db_session: Session
    ) -> None:
        batch = ingest_csv_batch(db_session, "lab_batch.csv", LAB_BATCH_CSV.encode("utf-8"))
        bgt_006 = batch.records[5]  # MISSING_DATA (rdw_pct)
        bgt_007 = batch.records[6]  # NEEDS_REVIEW (glucose=52 mmol/L, standardized exists!)

        assert bgt_006.status == RecordStatus.MISSING_DATA.value
        assert bgt_007.status == RecordStatus.NEEDS_REVIEW.value
        assert bgt_007.standardized_biomarkers is not None  # Doctor can inspect it

        with pytest.raises(RecordNotReadyError):
            approve_record(db_session, batch.id, bgt_006.id)

        with pytest.raises(RecordNotReadyError):
            approve_record(db_session, batch.id, bgt_007.id)

        with pytest.raises(RecordNotFoundError):
            approve_record(db_session, batch.id + 999, bgt_007.id)

    def test_doctor_view_shows_bgt_007_comparison_but_blocks_patient_report(
        self, db_session: Session
    ) -> None:
        batch = ingest_csv_batch(db_session, "lab_batch.csv", LAB_BATCH_CSV.encode("utf-8"))
        bgt_007 = batch.records[6]

        doc_view = build_doctor_view(bgt_007, lang="vi")
        assert isinstance(doc_view, DoctorView)
        assert doc_view.status == RecordStatus.NEEDS_REVIEW
        assert doc_view.can_approve is False
        assert doc_view.biological_age_display is None
        glucose_row = next(row for row in doc_view.biomarkers if row.key == "glucose")
        assert glucose_row.is_out_of_range is True
        assert glucose_row.raw_value == "52"

        # Patient report MUST be blocked for NEEDS_REVIEW even though standardized_biomarkers exists
        with pytest.raises(RecordNotReadyError):
            build_patient_report_view(bgt_007, lang="vi")

    @pytest.mark.parametrize("lang", ["vi", "en"])
    def test_patient_report_view_for_bgt_004_has_three_flags_and_no_forbidden_terms(
        self, db_session: Session, lang: str
    ) -> None:
        batch = ingest_csv_batch(db_session, "lab_batch.csv", LAB_BATCH_CSV.encode("utf-8"))
        bgt_004 = batch.records[3]

        view_before = build_patient_report_view(bgt_004, lang=lang)
        assert isinstance(view_before, PatientReportView)
        assert view_before.can_print is False
        assert len(view_before.biomarkers) == 9
        assert len(view_before.flags) == 3

        # Approve -> can_print becomes True
        approved = approve_record(db_session, batch.id, bgt_004.id, client_code="BGT-004")
        view_after = build_patient_report_view(approved, lang=lang)
        assert view_after.can_print is True

        # Check all patient-facing strings for Section 4.5 forbidden words
        all_patient_text = " ".join(
            [
                view_after.copy.title,
                view_after.copy.subtitle,
                view_after.copy.chronological_age_label,
                view_after.copy.biological_age_label,
                view_after.delta_summary,
                view_after.copy.biomarkers_heading,
                view_after.copy.flags_heading,
                view_after.copy.no_flags_message,
                view_after.copy.disclaimer,
                *(row.label for row in view_after.biomarkers),
                *(row.explanation for row in view_after.biomarkers),
                *view_after.flags,
            ]
        ).lower()

        for forbidden in FORBIDDEN_PATIENT_TERMS:
            assert forbidden not in all_patient_text


class TestPIILoggingProtection:
    def test_ingestion_and_approval_logs_contain_no_pii(
        self,
        db_session: Session,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        with caplog.at_level(logging.INFO):
            batch = ingest_csv_batch(db_session, "lab_batch.csv", LAB_BATCH_CSV.encode("utf-8"))
            bgt_001 = batch.records[0]
            approve_record(db_session, batch.id, bgt_001.id, client_code="BGT-001")

        full_log_text = caplog.text
        assert "event=batch_ingested" in full_log_text
        assert "event=record_approved" in full_log_text
        assert "client_code=BGT-001" in full_log_text

        # PII must never appear in logs (Section 4.6)
        assert "Trần Thị Mẫu" not in full_log_text
        assert "+84-000-000-001" not in full_log_text
        assert "1968-04-12" not in full_log_text
