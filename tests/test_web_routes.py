from __future__ import annotations

from collections.abc import Generator
import re

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from app.db.database import engine, get_db, init_db
from app.main import create_app
from tests.test_csv_classifier import HEADER, LAB_BATCH_CSV


@pytest.fixture()
def web_client() -> Generator[TestClient, None, None]:
    """FastAPI TestClient backed by a SAVEPOINT-isolated PostgreSQL session."""
    init_db()
    connection = engine.connect()
    outer_tx = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")

    app = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        yield session

    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        session.close()
        outer_tx.rollback()
        connection.close()


class TestWebUploadAndBatchList:
    def test_upload_page_loads_in_vi_and_en(self, web_client: TestClient) -> None:
        res_vi = web_client.get("/")
        assert res_vi.status_code == 200
        assert "Nhập tệp kết quả xét nghiệm máu" in res_vi.text
        assert 'accept=".csv,text/csv"' in res_vi.text

        res_en = web_client.get("/?lang=en")
        assert res_en.status_code == 200
        assert "Import Blood Lab Results" in res_en.text

    def test_upload_valid_csv_redirects_and_renders_all_eight_rows(
        self, web_client: TestClient
    ) -> None:
        res = web_client.post(
            "/batches/upload",
            files={"file": ("lab_batch.csv", LAB_BATCH_CSV.encode("utf-8"), "text/csv")},
            data={"lang": "vi"},
            follow_redirects=False,
        )
        assert res.status_code == 303
        location = res.headers["location"]
        assert re.match(r"^/batches/\d+\?lang=vi$", location)

        detail = web_client.get(location)
        assert detail.status_code == 200
        for code in ("BGT-001", "BGT-002", "BGT-003", "BGT-004", "BGT-005", "BGT-006", "BGT-007"):
            assert code in detail.text
        assert "Sẵn sàng" in detail.text
        assert "Thiếu dữ liệu" in detail.text
        assert "Cần kiểm tra lại" in detail.text
        # URLs in links must not contain patient full_name (Section 4.6)
        assert "Trần Thị Mẫu" not in detail.text

        # English version of the same batch list
        detail_en = web_client.get(location.replace("lang=vi", "lang=en"))
        assert detail_en.status_code == 200
        assert "Ready" in detail_en.text
        assert "Missing data" in detail_en.text
        assert "Needs review" in detail_en.text

    def test_upload_invalid_csv_returns_400_with_clear_error(
        self, web_client: TestClient
    ) -> None:
        res_empty = web_client.post(
            "/batches/upload",
            files={"file": ("empty.csv", b"   \n", "text/csv")},
            data={"lang": "vi"},
        )
        assert res_empty.status_code == 400
        assert "Tệp CSV rỗng" in res_empty.text

        res_missing = web_client.post(
            "/batches/upload",
            files={"file": ("bad.csv", b"client_code,glucose\nBGT-1,5.0\n", "text/csv")},
            data={"lang": "en"},
        )
        assert res_missing.status_code == 400
        assert "missing required columns" in res_missing.text.lower()

    def test_batch_list_status_filter_and_date_sorting(self, web_client: TestClient) -> None:
        res = web_client.post(
            "/batches/upload",
            files={"file": ("lab_batch.csv", LAB_BATCH_CSV.encode("utf-8"), "text/csv")},
            data={"lang": "vi"},
            follow_redirects=False,
        )
        batch_url = res.headers["location"].split("?")[0]

        # Filter READY -> only BGT-001, BGT-003, BGT-004
        ready_html = web_client.get(f"{batch_url}?lang=vi&status=READY").text
        for code in ("BGT-001", "BGT-003", "BGT-004"):
            assert code in ready_html
        for excluded in ("BGT-002", "BGT-005", "BGT-006", "BGT-007"):
            assert excluded not in ready_html

        # Filter MISSING_DATA -> only BGT-006, single reason rendered without bullet <ul>
        missing_html = web_client.get(f"{batch_url}?lang=vi&status=MISSING_DATA").text
        assert "BGT-006" in missing_html
        assert "BGT-001" not in missing_html
        assert '<ul class="reason-list">' not in missing_html

        # Sort by sample_date desc -> 2026-11-24 (BGT-007) appears before 2026-11-20 (BGT-001)
        desc_html = web_client.get(f"{batch_url}?lang=vi&sort=date_desc").text
        assert desc_html.index("BGT-007") < desc_html.index("BGT-001")
        # Language switcher preserves sort param
        assert "lang=en&sort=date_desc" in desc_html

        # Sort by sample_date asc -> 2026-11-20 (BGT-001) appears before 2026-11-24 (BGT-007)
        asc_html = web_client.get(f"{batch_url}?lang=vi&sort=date_asc").text
        assert asc_html.index("BGT-001") < asc_html.index("BGT-007")

    def test_batch_list_sql_pagination_and_multi_reason_bullets(
        self, web_client: TestClient
    ) -> None:
        # 25 rows: first 24 READY, 25th row has 2 missing markers (multiple reasons -> bullet list)
        rows = [HEADER]
        for idx in range(1, 25):
            rows.append(
                f"P-{idx:03d},Khách {idx},+84-000-{idx:04d},1968-04-12,F,2026-11-20,"
                "44,g/L,70,umol/L,5.2,mmol/L,1.2,mg/L,32,90,12.8,70,5.8"
            )
        rows.append(
            "P-025,Khách 25,+84-000-0025,1968-04-12,F,2026-11-20,"
            ",g/L,70,umol/L,5.2,mmol/L,1.2,mg/L,32,90,,70,5.8"
        )
        res = web_client.post(
            "/batches/upload",
            files={"file": ("large.csv", "\n".join(rows).encode("utf-8"), "text/csv")},
            data={"lang": "vi"},
            follow_redirects=False,
        )
        batch_url = res.headers["location"].split("?")[0]

        page1 = web_client.get(f"{batch_url}?lang=vi&page=1")
        assert page1.status_code == 200
        assert "P-001" in page1.text
        assert "P-020" in page1.text
        assert "P-021" not in page1.text
        assert "Hiển thị 1–20 / 25" in page1.text
        assert "Trang 1 / 2" in page1.text

        page2 = web_client.get(f"{batch_url}?lang=vi&page=2")
        assert page2.status_code == 200
        assert "P-021" in page2.text
        assert "P-025" in page2.text
        assert "P-001" not in page2.text
        assert "Hiển thị 21–25 / 25" in page2.text
        # P-025 has 2 missing markers -> renders bulleted reason-list
        assert '<ul class="reason-list">' in page2.text

        # Out-of-range page safely clamps to last page (page 2)
        clamped = web_client.get(f"{batch_url}?lang=vi&page=99")
        assert clamped.status_code == 200
        assert "Trang 2 / 2" in clamped.text
        assert "P-025" in clamped.text


class TestDoctorReviewAndApprovalRoutes:
    def _upload_sample_batch(self, web_client: TestClient) -> int:
        res = web_client.post(
            "/batches/upload",
            files={"file": ("lab_batch.csv", LAB_BATCH_CSV.encode("utf-8"), "text/csv")},
            data={"lang": "vi"},
            follow_redirects=False,
        )
        assert res.status_code == 303
        match = re.match(r"^/batches/(\d+)\?", res.headers["location"])
        assert match is not None
        return int(match.group(1))

    def _extract_doctor_url(self, batch_html: str, client_code: str) -> str:
        pattern = rf'href="(/batches/\d+/clients/{re.escape(client_code)}/\d+/doctor\?lang=\w+)"'
        match = re.search(pattern, batch_html)
        assert match is not None, f"Doctor link not found for {client_code}"
        return match.group(1)

    def test_doctor_view_and_approval_flow_for_ready_and_non_ready_records(
        self, web_client: TestClient
    ) -> None:
        batch_id = self._upload_sample_batch(web_client)
        batch_html = web_client.get(f"/batches/{batch_id}?lang=vi").text

        # BGT-001 (READY): Doctor view shows PhenoAge 48.4, narrative verification card, and Approve button
        bgt001_url = self._extract_doctor_url(batch_html, "BGT-001")
        doc_001 = web_client.get(bgt001_url)
        assert doc_001.status_code == 200
        assert "PhenoAge" in doc_001.text
        assert "48.4" in doc_001.text
        assert "narrative-review-card" in doc_001.text
        assert "Duyệt báo cáo" in doc_001.text

        # Approve BGT-001 -> 303 redirect with approved=1
        approve_url = bgt001_url.split("?")[0].replace("/doctor", "/approve")
        approve_res = web_client.post(
            approve_url,
            data={"lang": "vi"},
            follow_redirects=False,
        )
        assert approve_res.status_code == 303
        assert "approved=1" in approve_res.headers["location"]

        after_approve = web_client.get(approve_res.headers["location"])
        assert after_approve.status_code == 200
        assert "Đã duyệt" in after_approve.text
        assert "Mở báo cáo 1 trang" in after_approve.text

        # BGT-005 (NEEDS_REVIEW due to CRP "<0.2"): still shows standardized values for the 8 valid markers
        bgt005_url = self._extract_doctor_url(batch_html, "BGT-005")
        doc_005 = web_client.get(bgt005_url)
        assert doc_005.status_code == 200
        assert "43" in doc_005.text
        assert "Hợp lệ" in doc_005.text

        # BGT-007 (NEEDS_REVIEW): Shows raw 52 mmol/L comparison, NO narrative card, NO approve button, POST approve -> 400
        bgt007_url = self._extract_doctor_url(batch_html, "BGT-007")
        doc_007 = web_client.get(bgt007_url)
        assert doc_007.status_code == 200
        assert "Ngoài miền hợp lý" in doc_007.text
        assert "narrative-review-card" not in doc_007.text
        assert "Duyệt báo cáo" not in doc_007.text

        approve_007_url = bgt007_url.split("?")[0].replace("/doctor", "/approve")
        bad_approve = web_client.post(approve_007_url, data={"lang": "vi"})
        assert bad_approve.status_code == 400

        # Wrong client_code in URL -> 404
        tampered_url = bgt001_url.replace("/clients/BGT-001/", "/clients/BGT-999/")
        assert web_client.get(tampered_url).status_code == 404

    def test_csv_values_are_html_escaped_against_xss(self, web_client: TestClient) -> None:
        xss_csv = "\n".join(
            [
                HEADER,
                'BGT-XSS,<script>alert("xss")</script>,+84-000,1968-04-12,F,2026-11-20,44,g/L,70,umol/L,5.2,mmol/L,1.2,mg/L,32,90,12.8,70,5.8',
            ]
        )
        res = web_client.post(
            "/batches/upload",
            files={"file": ("xss.csv", xss_csv.encode("utf-8"), "text/csv")},
            data={"lang": "vi"},
            follow_redirects=False,
        )
        assert res.status_code == 303
        batch_html = web_client.get(res.headers["location"]).text
        doc_url = self._extract_doctor_url(batch_html, "BGT-XSS")
        doc_html = web_client.get(doc_url).text
        assert '<script>alert("xss")</script>' not in doc_html
        assert "&lt;script&gt;alert(&#34;xss&#34;)&lt;/script&gt;" in doc_html


class TestPatientReportRoute:
    FORBIDDEN_TERMS = (
        "phenoage",
        "trẻ hóa",
        "đảo ngược tuổi",
        "chống lão hóa",
        "anti-aging",
    )

    def _upload_and_get_batch(self, web_client: TestClient) -> tuple[int, str]:
        res = web_client.post(
            "/batches/upload",
            files={"file": ("lab_batch.csv", LAB_BATCH_CSV.encode("utf-8"), "text/csv")},
            data={"lang": "vi"},
            follow_redirects=False,
        )
        assert res.status_code == 303
        location = res.headers["location"]
        match = re.match(r"^/batches/(\d+)\?", location)
        assert match is not None
        return int(match.group(1)), web_client.get(location).text

    def _extract_report_url(self, batch_html: str, client_code: str) -> str:
        pattern = rf'href="(/batches/\d+/clients/{re.escape(client_code)}/\d+/report\?lang=\w+)"'
        match = re.search(pattern, batch_html)
        assert match is not None, f"Report link not found for {client_code}"
        return match.group(1)

    @pytest.mark.parametrize("lang", ["vi", "en"])
    def test_ready_reports_render_without_forbidden_terms_and_enforce_approval_gate(
        self, web_client: TestClient, lang: str
    ) -> None:
        _, batch_html = self._upload_and_get_batch(web_client)

        # BGT-004 (3 flags) before approval -> unapproved & print button disabled
        report_004_url = self._extract_report_url(batch_html, "BGT-004").replace(
            "lang=vi", f"lang={lang}"
        )
        res_before = web_client.get(report_004_url)
        assert res_before.status_code == 200
        html_before = res_before.text
        assert 'class="is-unapproved"' in html_before
        assert 'id="print-report-btn" disabled' in html_before
        assert "Phạm Văn Giả" in html_before
        assert "narrative-box" in html_before
        assert "7.8" in html_before
        assert "14.6" in html_before

        # Strict Section 4.5 forbidden words check across entire HTML response
        lowered = html_before.lower()
        for term in self.FORBIDDEN_TERMS:
            assert term not in lowered

        # Approve BGT-004 -> print button unlocked
        approve_url = report_004_url.split("?")[0].replace("/report", "/approve")
        assert web_client.post(approve_url, data={"lang": lang}, follow_redirects=False).status_code == 303

        res_after = web_client.get(report_004_url)
        assert res_after.status_code == 200
        assert 'class="is-unapproved"' not in res_after.text
        assert 'id="print-report-btn" disabled' not in res_after.text
        assert 'id="print-report-btn"' in res_after.text

        # BGT-001 (48.4) and BGT-003 (CRP 4.0 mg/L) also render cleanly
        for code, marker_val in (("BGT-001", "48.4"), ("BGT-003", "4.0")):
            url = self._extract_report_url(batch_html, code).replace("lang=vi", f"lang={lang}")
            resp = web_client.get(url)
            assert resp.status_code == 200
            assert marker_val in resp.text
            for term in self.FORBIDDEN_TERMS:
                assert term not in resp.text.lower()

    def test_non_ready_records_cannot_open_report_route(self, web_client: TestClient) -> None:
        _, batch_html = self._upload_and_get_batch(web_client)
        for code in ("BGT-006", "BGT-007"):
            pattern = rf'href="(/batches/\d+/clients/{re.escape(code)}/\d+)/doctor\?lang=\w+"'
            match = re.search(pattern, batch_html)
            assert match is not None
            report_url = f"{match.group(1)}/report?lang=vi"
            assert web_client.get(report_url).status_code == 400

    def test_special_character_client_code_is_url_encoded(self, web_client: TestClient) -> None:
        special_csv = "\n".join(
            [
                HEADER,
                "BGT 01,Test User,+84-000,1968-04-12,F,2026-11-20,44,g/L,70,umol/L,5.2,mmol/L,1.2,mg/L,32,90,12.8,70,5.8",
            ]
        )
        res = web_client.post(
            "/batches/upload",
            files={"file": ("special.csv", special_csv.encode("utf-8"), "text/csv")},
            data={"lang": "vi"},
            follow_redirects=False,
        )
        assert res.status_code == 303
        batch_html = web_client.get(res.headers["location"]).text
        assert "BGT%2001" in batch_html
        match = re.search(r'href="(/batches/\d+/clients/BGT%2001/\d+/report\?lang=vi)"', batch_html)
        assert match is not None
        assert web_client.get(match.group(1)).status_code == 200

    def test_empty_client_code_row_can_still_be_inspected_in_doctor_view(
        self, web_client: TestClient
    ) -> None:
        missing_code_csv = "\n".join(
            [
                HEADER,
                ",Khách Thiếu Mã,+84-000,1968-04-12,F,2026-11-20,44,g/L,70,umol/L,5.2,mmol/L,1.2,mg/L,32,90,12.8,70,5.8",
            ]
        )
        res = web_client.post(
            "/batches/upload",
            files={"file": ("missing_code.csv", missing_code_csv.encode("utf-8"), "text/csv")},
            data={"lang": "vi"},
            follow_redirects=False,
        )
        assert res.status_code == 303
        batch_html = web_client.get(res.headers["location"]).text
        match = re.search(r'href="(/batches/\d+/clients/_missing/\d+/doctor\?lang=vi)"', batch_html)
        assert match is not None
        doc_resp = web_client.get(match.group(1))
        assert doc_resp.status_code == 200
        assert "Thiếu mã khách" in doc_resp.text

    def test_oversized_upload_returns_400(self, web_client: TestClient) -> None:
        oversized = b"a" * (5 * 1024 * 1024 + 10)
        res = web_client.post(
            "/batches/upload",
            files={"file": ("huge.csv", oversized, "text/csv")},
            data={"lang": "vi"},
        )
        assert res.status_code == 400
        assert "5 MB" in res.text

    @pytest.mark.parametrize("lang", ["vi", "en"])
    def test_all_four_flags_patient_report_renders_cleanly_without_forbidden_terms(
        self, web_client: TestClient, lang: str
    ) -> None:
        # Albumin 32 (<35), Glucose 8.2 (>=7.0), CRP 9.5 (>5), RDW 15.2 (>=14.5) -> 4 flags
        four_flags_csv = "\n".join(
            [
                HEADER,
                "BGT-4FL,Phạm Bốn Cờ,+84-000,1955-06-18,M,2026-11-22,32,g/L,115,umol/L,8.2,mmol/L,9.5,mg/L,20,96,15.2,104,8.4",
            ]
        )
        res = web_client.post(
            "/batches/upload",
            files={"file": ("four_flags.csv", four_flags_csv.encode("utf-8"), "text/csv")},
            data={"lang": lang},
            follow_redirects=False,
        )
        assert res.status_code == 303
        batch_html = web_client.get(res.headers["location"]).text
        report_url = self._extract_report_url(batch_html, "BGT-4FL")
        resp = web_client.get(report_url)
        assert resp.status_code == 200
        assert "age-kpi-bio-older" in resp.text
        lowered = resp.text.lower()
        for term in self.FORBIDDEN_TERMS:
            assert term not in lowered
