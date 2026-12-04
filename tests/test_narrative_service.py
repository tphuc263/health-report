from __future__ import annotations

from collections.abc import Generator
import json
import logging

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.database import engine, init_db
from app.db.models import LabRecord, NarrativeCache
from app.services.batch_service import ingest_csv_batch
from app.services.narrative_service import (
    OllamaUnavailableError,
    SOURCE_OLLAMA_VERIFIED,
    SOURCE_TEMPLATE_FALLBACK,
    build_narrative_input,
    compute_input_hash,
    get_or_generate_narrative,
    render_fallback_narrative,
    verify_narrative,
)
from tests.test_csv_classifier import HEADER, LAB_BATCH_CSV


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    """Isolated PostgreSQL session wrapped in an outer transaction + SAVEPOINT rollback."""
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


def _load_sample_records(db: Session) -> dict[str, LabRecord]:
    batch = ingest_csv_batch(db, "lab_batch.csv", LAB_BATCH_CSV.encode("utf-8"))
    by_code: dict[str, LabRecord] = {}
    for rec in batch.records:
        if rec.client_code not in by_code:
            by_code[rec.client_code] = rec
    return by_code


class TestNarrativeVerifier:
    def test_accepts_grounded_vi_narrative_with_comma_decimals_and_matching_sign(
        self, db_session: Session
    ) -> None:
        records = _load_sample_records(db_session)
        payload = build_narrative_input(records["BGT-001"], lang="vi")  # Female -> Chị
        assert payload.vi_pronoun == "Chị"

        text = (
            "Tuổi sinh học ước tính của Chị là 48,4 tuổi (chênh lệch -10,2 tuổi so với tuổi theo năm sinh 58,6 tuổi). "
            "Các chỉ số hiện chưa ghi nhận cảnh báo đặc biệt; Chị nên duy trì khám định kỳ."
        )
        result = verify_narrative(text, payload)
        assert result.ok is True
        assert result.reason is None
        assert "48,4" in result.verified_numbers
        assert "-10,2" in result.verified_numbers
        assert "58,6" in result.verified_numbers

    def test_accepts_crp_retest_window_only_when_elevated_crp_flag_exists(
        self, db_session: Session
    ) -> None:
        records = _load_sample_records(db_session)
        payload_004 = build_narrative_input(records["BGT-004"], lang="vi")  # Male -> Anh
        payload_001 = build_narrative_input(records["BGT-001"], lang="vi")  # Female -> Chị
        assert payload_004.vi_pronoun == "Anh"

        # BGT-004 has elevated CRP (8.0 mg/L) -> "2–4 tuần" and "8" (== 8.0) are grounded.
        text_004 = (
            "Tuổi sinh học ước tính của Anh là 86.4 tuổi, cao hơn +14.9 tuổi so với tuổi theo năm sinh 71.4 tuổi. "
            "Anh nên trao đổi bác sĩ về đường huyết 7.8 mmol/L, RDW 14.6% và đo lại CRP 8 mg/L sau 2–4 tuần."
        )
        res_004 = verify_narrative(text_004, payload_004)
        assert res_004.ok is True

        # BGT-001 does NOT have elevated CRP -> mentioning "2–4 tuần" must be rejected!
        text_001_bad = (
            "Tuổi sinh học ước tính của Chị là 48.4 tuổi, thấp hơn 10.2 tuổi so với tuổi 58.6 tuổi. "
            "Chị có thể kiểm tra lại sau 2–4 tuần để yên tâm."
        )
        res_001 = verify_narrative(text_001_bad, payload_001)
        assert res_001.ok is False
        assert res_001.reason == "ungrounded_number"

    @pytest.mark.parametrize(
        "bad_text",
        [
            # Invented count "9"
            "Từ 9 chỉ số, tuổi sinh học ước tính của Chị là 48.4 tuổi, thấp hơn 10.2 tuổi so với 58.6 tuổi.",
            # Invented age threshold "50"
            "Với người trên 50 tuổi, tuổi sinh học ước tính của Chị là 48.4 tuổi so với 58.6 tuổi.",
            # Wrong sign (+10.2 instead of -10.2)
            "Tuổi sinh học ước tính của Chị là 48.4 tuổi, chênh lệch +10.2 tuổi so với tuổi 58.6 tuổi.",
            # Truncated/rounded age (48 instead of 48.4)
            "Tuổi sinh học ước tính của Chị là 48 tuổi, thấp hơn tuổi theo năm sinh 58.6 tuổi.",
            # Superscript digit in prose
            "Tuổi sinh học ước tính của Chị là 48.4 tuổi so với 58.6 tuổi, bạch cầu 5.8 10³/µL ổn định.",
        ],
    )
    def test_rejects_ungrounded_wrong_sign_or_rounded_numbers(
        self, db_session: Session, bad_text: str
    ) -> None:
        records = _load_sample_records(db_session)
        payload = build_narrative_input(records["BGT-001"], lang="vi")
        result = verify_narrative(bad_text, payload)
        assert result.ok is False
        assert result.reason == "ungrounded_number"

    def test_rejects_wrong_mental_subtraction_on_bgt_004(self, db_session: Session) -> None:
        """BGT-004 displays 86.4 and 71.4 while true unrounded delta is +14.9 (NOT 15.0)."""
        records = _load_sample_records(db_session)
        payload = build_narrative_input(records["BGT-004"], lang="vi")
        text = (
            "Tuổi sinh học ước tính của Anh là 86.4 tuổi, cao hơn 15.0 tuổi so với tuổi 71.4 tuổi. "
            "Anh nên trao đổi bác sĩ về đường huyết 7.8 mmol/L."
        )
        result = verify_narrative(text, payload)
        assert result.ok is False
        assert result.reason == "ungrounded_number"

    @pytest.mark.parametrize(
        "forbidden_snippet",
        [
            "Chỉ số PhenoAge của Chị là 48.4 tuổi so với tuổi 58.6 tuổi và chưa có dấu hiệu bất thường.",
            "Tuổi sinh học ước tính của Chị là 48.4 tuổi so với 58.6 tuổi, cho thấy hiệu quả trẻ hóa rõ rệt.",
            "Tuổi sinh học ước tính của Chị là 48.4 tuổi so với 58.6 tuổi, giúp đảo ngược tuổi tự nhiên.",
            "Tuổi sinh học ước tính của Chị là 48.4 tuổi so với 58.6 tuổi, phản ánh khả năng chống lão hóa tốt.",
            "Tuổi sinh học ước tính của Chị là 48.4 tuổi so với 58.6 tuổi, mang tính anti-aging tích cực.",
        ],
    )
    def test_rejects_section_4_5_forbidden_terms(
        self, db_session: Session, forbidden_snippet: str
    ) -> None:
        records = _load_sample_records(db_session)
        payload = build_narrative_input(records["BGT-001"], lang="vi")
        result = verify_narrative(forbidden_snippet, payload)
        assert result.ok is False
        assert result.reason == "forbidden_term"

    def test_rejects_diagnostic_claims_tone_violations_and_bad_format(
        self, db_session: Session
    ) -> None:
        records = _load_sample_records(db_session)
        payload_004 = build_narrative_input(records["BGT-004"], lang="vi")
        payload_001 = build_narrative_input(records["BGT-001"], lang="vi")

        diag = verify_narrative(
            "Tuổi sinh học ước tính của Anh là 86.4 tuổi so với 71.4 tuổi; đường huyết 7.8 mmol/L cho thấy bệnh tiểu đường.",
            payload_004,
        )
        assert diag.ok is False
        assert diag.reason == "diagnostic_claim"

        informal = verify_narrative(
            "Tuổi sinh học ước tính của bạn là 48.4 tuổi, thấp hơn 10.2 tuổi so với tuổi theo năm sinh 58.6 tuổi.",
            payload_001,
        )
        assert informal.ok is False
        assert informal.reason == "tone_violation"

        wrong_gender = verify_narrative(
            "Tuổi sinh học ước tính của Anh là 48.4 tuổi, thấp hơn 10.2 tuổi so với tuổi theo năm sinh 58.6 tuổi.",
            payload_001,  # Female client must be addressed as Chị
        )
        assert wrong_gender.ok is False
        assert wrong_gender.reason == "tone_violation"

        markdown = verify_narrative(
            "Tuổi sinh học ước tính của Chị là **48.4** tuổi, thấp hơn 10.2 tuổi so với tuổi 58.6 tuổi.",
            payload_001,
        )
        assert markdown.ok is False
        assert markdown.reason == "invalid_format"

        too_long = verify_narrative(
            "Tuổi sinh học ước tính của Chị là 48.4 tuổi, thấp hơn 10.2 tuổi so với tuổi theo năm sinh 58.6 tuổi. "
            + ("Chị nên duy trì thói quen sinh hoạt lành mạnh mỗi ngày. " * 6),
            payload_001,
        )
        assert too_long.ok is False
        assert too_long.reason == "length_out_of_bounds"

        missing_flag = verify_narrative(
            "Tuổi sinh học ước tính của Anh là 86.4 tuổi, cao hơn 14.9 tuổi so với tuổi theo năm sinh 71.4 tuổi. "
            "Anh nên trao đổi thêm với bác sĩ trong lần khám tới.",
            payload_004,
        )
        assert missing_flag.ok is False
        assert missing_flag.reason == "missing_flagged_marker"


class TestFallbackTemplates:
    @pytest.mark.parametrize("lang", ["vi", "en"])
    @pytest.mark.parametrize("code", ["BGT-001", "BGT-003", "BGT-004"])
    def test_deterministic_fallback_always_passes_strict_verifier(
        self, db_session: Session, lang: str, code: str
    ) -> None:
        records = _load_sample_records(db_session)
        payload = build_narrative_input(records[code], lang=lang)
        text = render_fallback_narrative(payload)
        verification = verify_narrative(text, payload)
        assert verification.ok is True, f"{code} ({lang}) failed: {verification}"

    @pytest.mark.parametrize("lang", ["vi", "en"])
    def test_four_flag_fallback_stays_within_one_page_length_budget(
        self, db_session: Session, lang: str
    ) -> None:
        four_flags_csv = "\n".join(
            [
                HEADER,
                "BGT-4FL,Phạm Bốn Cờ,+84-000,1955-06-18,M,2026-11-22,32,g/L,115,umol/L,8.2,mmol/L,9.5,mg/L,20,96,15.2,104,8.4",
            ]
        )
        batch = ingest_csv_batch(db_session, "four.csv", four_flags_csv.encode("utf-8"))
        payload = build_narrative_input(batch.records[0], lang=lang)
        text = render_fallback_narrative(payload)
        verification = verify_narrative(text, payload)
        assert verification.ok is True, f"4-flag fallback ({lang}) failed: {verification}"


class TestNarrativeOrchestrationAndCache:
    def _enabled_settings(self, model: str = "pytest-mock-model:7b") -> Settings:
        return Settings(ollama_enabled=True, ollama_model=model)

    def test_retry_fixes_first_attempt_hallucination_and_caches_verified_result(
        self, db_session: Session
    ) -> None:
        records = _load_sample_records(db_session)
        bgt_001 = records["BGT-001"]
        calls: list[list[dict[str, str]]] = []

        def flaky_then_valid(messages: list[dict[str, str]]) -> str:
            calls.append(messages)
            if len(calls) == 1:
                # Hallucinates "9" on first attempt
                return (
                    "Dựa trên 9 chỉ số máu, tuổi sinh học ước tính của Chị là 48.4 tuổi, "
                    "thấp hơn 10.2 tuổi so với tuổi theo năm sinh 58.6 tuổi."
                )
            return (
                "Tuổi sinh học ước tính của Chị là 48.4 tuổi, thấp hơn 10.2 tuổi so với tuổi theo năm sinh là 58.6 tuổi. "
                "Các chỉ số xét nghiệm hiện chưa ghi nhận dấu hiệu cần trao đổi khẩn; Chị nên duy trì kiểm tra sức khỏe định kỳ."
            )

        settings = self._enabled_settings()
        first = get_or_generate_narrative(
            db_session, bgt_001, lang="vi", settings=settings, caller=flaky_then_valid
        )
        assert first.source == SOURCE_OLLAMA_VERIFIED
        assert first.cache_hit is False
        assert first.fallback_reason is None
        assert len(calls) == 2

        # Second call with same record MUST hit PostgreSQL cache (0 additional Ollama calls)
        second = get_or_generate_narrative(
            db_session, bgt_001, lang="vi", settings=settings, caller=flaky_then_valid
        )
        assert second.source == SOURCE_OLLAMA_VERIFIED
        assert second.cache_hit is True
        assert second.text == first.text
        assert len(calls) == 2

        # Uploading a brand-new batch with identical clinical values MUST return identical cached text!
        batch_2 = ingest_csv_batch(db_session, "lab_batch_copy.csv", LAB_BATCH_CSV.encode("utf-8"))
        bgt_001_copy = batch_2.records[0]
        third = get_or_generate_narrative(
            db_session, bgt_001_copy, lang="vi", settings=settings, caller=flaky_then_valid
        )
        assert third.cache_hit is True
        assert third.text == first.text
        assert third.input_hash == first.input_hash
        assert len(calls) == 2

    def test_persistent_hallucination_falls_back_to_template_and_caches_rejection(
        self, db_session: Session
    ) -> None:
        records = _load_sample_records(db_session)
        bgt_004 = records["BGT-004"]
        call_count = 0

        def hallucinating_ollama(_messages: list[dict[str, str]]) -> str:
            nonlocal call_count
            call_count += 1
            return (
                "Tuổi sinh học ước tính của Anh là 99.9 tuổi, cao hơn 14.9 tuổi so với tuổi 71.4 tuổi. "
                "Đường huyết 7.8 mmol/L cần trao đổi bác sĩ."
            )

        settings = self._enabled_settings()
        first = get_or_generate_narrative(
            db_session, bgt_004, lang="vi", settings=settings, caller=hallucinating_ollama
        )
        assert first.source == SOURCE_TEMPLATE_FALLBACK
        assert first.fallback_reason == "ungrounded_number"
        assert "99.9" not in first.text
        assert "86.4" in first.text
        assert call_count == 2  # initial attempt + 1 deterministic retry

        # Cached rejection prevents repeated wasted Ollama calls
        second = get_or_generate_narrative(
            db_session, bgt_004, lang="vi", settings=settings, caller=hallucinating_ollama
        )
        assert second.cache_hit is True
        assert second.text == first.text
        assert call_count == 2

    def test_forbidden_term_from_ollama_falls_back_cleanly(self, db_session: Session) -> None:
        records = _load_sample_records(db_session)
        bgt_001 = records["BGT-001"]

        def forbidden_ollama(_messages: list[dict[str, str]]) -> str:
            return (
                "Kết quả PhenoAge của Chị là 48.4 tuổi, thấp hơn 10.2 tuổi so với tuổi 58.6 tuổi, "
                "cho thấy hiệu quả chống lão hóa tuyệt vời."
            )

        res = get_or_generate_narrative(
            db_session,
            bgt_001,
            lang="vi",
            settings=self._enabled_settings(),
            caller=forbidden_ollama,
        )
        assert res.source == SOURCE_TEMPLATE_FALLBACK
        assert res.fallback_reason == "forbidden_term"
        assert "phenoage" not in res.text.lower()
        assert "chống lão hóa" not in res.text.lower()

    def test_ollama_offline_falls_back_without_poisoning_cache(self, db_session: Session) -> None:
        records = _load_sample_records(db_session)
        bgt_003 = records["BGT-003"]
        settings = self._enabled_settings()

        def offline_caller(_messages: list[dict[str, str]]) -> str:
            raise OllamaUnavailableError("Connection refused")

        offline_res = get_or_generate_narrative(
            db_session, bgt_003, lang="en", settings=settings, caller=offline_caller
        )
        assert offline_res.source == SOURCE_TEMPLATE_FALLBACK
        assert offline_res.fallback_reason == "ollama_unavailable"
        assert offline_res.cache_hit is False

        # Ensure transient network error was NOT cached in PostgreSQL
        cached_count = db_session.scalar(
            select(func.count())
            .select_from(NarrativeCache)
            .where(NarrativeCache.input_hash == offline_res.input_hash)
        )
        assert cached_count == 0

        # Once Ollama comes back online, the very next call produces an ollama_verified entry!
        payload = build_narrative_input(bgt_003, lang="en")
        valid_en = (
            f"Your estimated biological age is {payload.biological_age_display} years, "
            f"{payload.age_delta_abs_display} years lower than your chronological age of "
            f"{payload.chronological_age_display} years. "
            "No follow-up flags were triggered in your results, so please keep up routine checkups."
        )
        online_res = get_or_generate_narrative(
            db_session, bgt_003, lang="en", settings=settings, caller=lambda _m: valid_en
        )
        assert online_res.source == SOURCE_OLLAMA_VERIFIED
        assert online_res.text == valid_en

    def test_input_hash_separates_language_and_model(self, db_session: Session) -> None:
        records = _load_sample_records(db_session)
        bgt_001 = records["BGT-001"]

        vi_payload = build_narrative_input(bgt_001, lang="vi")
        en_payload = build_narrative_input(bgt_001, lang="en")

        h_vi_7b = compute_input_hash(vi_payload, model_name="qwen2.5:7b")
        h_en_7b = compute_input_hash(en_payload, model_name="qwen2.5:7b")
        h_vi_3b = compute_input_hash(vi_payload, model_name="qwen2.5:3b")

        assert len({h_vi_7b, h_en_7b, h_vi_3b}) == 3

    def test_zero_pii_sent_to_ollama_prompt_or_logged(
        self,
        db_session: Session,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        records = _load_sample_records(db_session)
        bgt_001 = records["BGT-001"]
        captured_messages: list[dict[str, str]] = []

        def spy_ollama(messages: list[dict[str, str]]) -> str:
            captured_messages.extend(messages)
            return (
                "Tuổi sinh học ước tính của Chị là 48.4 tuổi, thấp hơn 10.2 tuổi so với tuổi theo năm sinh là 58.6 tuổi. "
                "Các chỉ số hiện chưa ghi nhận dấu hiệu cần lưu ý đặc biệt; Chị nên duy trì khám sức khỏe định kỳ."
            )

        with caplog.at_level(logging.INFO):
            res = get_or_generate_narrative(
                db_session,
                bgt_001,
                lang="vi",
                settings=self._enabled_settings(),
                caller=spy_ollama,
            )

        assert res.source == SOURCE_OLLAMA_VERIFIED
        serialized_prompt = json.dumps(captured_messages, ensure_ascii=False)
        for pii in ("Trần Thị Mẫu", "+84-000-000-001", "1968-04-12", "BGT-001", "2026-11-20"):
            assert pii not in serialized_prompt

        for pii in ("Trần Thị Mẫu", "+84-000-000-001", "1968-04-12"):
            assert pii not in caplog.text
