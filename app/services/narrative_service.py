from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import hashlib
import json
import logging
import re
import socket
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.logging import log_safe_event
from app.db.models import LabRecord, NarrativeCache
from app.domain.models import (
    BIOMARKER_LABELS_EN,
    BIOMARKER_LABELS_VI,
    BiomarkerKey,
    RecordStatus,
    STANDARD_UNITS,
)
from app.services.i18n import Lang, normalize_lang

logger = logging.getLogger(__name__)

PROMPT_VERSION = "v1"
SOURCE_OLLAMA_VERIFIED = "ollama_verified"
SOURCE_TEMPLATE_FALLBACK = "template_fallback"

MIN_NARRATIVE_CHARS = 40
MAX_NARRATIVE_CHARS = 340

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

# Short, readable clinical names for concise patient narratives.
_SHORT_MARKER_NAMES: dict[Lang, dict[str, str]] = {
    "vi": {
        BiomarkerKey.ALBUMIN.value: "Albumin",
        BiomarkerKey.CREATININE.value: "Creatinine",
        BiomarkerKey.GLUCOSE.value: "đường huyết lúc đói",
        BiomarkerKey.CRP.value: "CRP",
        BiomarkerKey.LYMPH_PCT.value: "Lympho",
        BiomarkerKey.MCV_FL.value: "MCV",
        BiomarkerKey.RDW_PCT.value: "RDW",
        BiomarkerKey.ALP_U_L.value: "ALP",
        BiomarkerKey.WBC_10E3_UL.value: "bạch cầu",
    },
    "en": {
        BiomarkerKey.ALBUMIN.value: "albumin",
        BiomarkerKey.CREATININE.value: "creatinine",
        BiomarkerKey.GLUCOSE.value: "fasting glucose",
        BiomarkerKey.CRP.value: "CRP",
        BiomarkerKey.LYMPH_PCT.value: "lymphocytes",
        BiomarkerKey.MCV_FL.value: "MCV",
        BiomarkerKey.RDW_PCT.value: "RDW",
        BiomarkerKey.ALP_U_L.value: "ALP",
        BiomarkerKey.WBC_10E3_UL.value: "white blood cells",
    },
}

# Section 4.5 forbidden patient-facing terms (checked case-insensitively).
FORBIDDEN_PATIENT_TERMS: tuple[str, ...] = (
    "phenoage",
    "pheno age",
    "levine",
    "trẻ hóa",
    "đảo ngược tuổi",
    "đảo ngược lão hóa",
    "chống lão hóa",
    "anti-aging",
    "anti aging",
    "antiaging",
    "reverse aging",
    "rejuvenat",
)

# Diagnostic or alarmist terms prohibited in patient-facing summaries.
FORBIDDEN_DIAGNOSIS_TERMS: tuple[str, ...] = (
    "chẩn đoán",
    "mắc bệnh",
    "tiểu đường",
    "đái tháo đường",
    "suy thận",
    "ung thư",
    "nhiễm trùng máu",
    "diagnosed",
    "diagnosis",
    "diabetes",
    "diabetic",
    "kidney failure",
    "cancer",
    "sepsis",
)

# Extracts numeric tokens with optional leading sign (never treating a range hyphen like 2-4 as negative).
_NUMBER_TOKEN_RE = re.compile(r"(?:(?<![0-9.,])([+-]))?([0-9]+(?:[.,][0-9]+)?)")
_SUPERSCRIPT_DIGIT_RE = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹]")
_INFORMAL_VI_PRONOUN_RE = re.compile(r"(?<!\w)(?:bạn|anh/cô|cô/chú)(?!\w)", re.IGNORECASE)
_EN_SECOND_PERSON_RE = re.compile(r"(?<!\w)(you|your)(?!\w)", re.IGNORECASE)
_MARKDOWN_RE = re.compile(r"(\*\*|__|##|`|^\s*[-*•]\s)", re.MULTILINE)


class OllamaUnavailableError(RuntimeError):
    """Raised when the local Ollama server is unreachable, times out, or lacks the model."""


@dataclass(frozen=True)
class NarrativeBiomarkerInput:
    key: str
    label: str
    value_display: str
    unit: str


@dataclass(frozen=True)
class NarrativeFlagInput:
    code: str
    biomarker: str
    label: str
    value_display: str
    unit: str
    message: str


@dataclass(frozen=True)
class NarrativeInput:
    """Zero-PII canonical clinical payload used for hashing, prompting, and verification."""

    lang: Lang
    chronological_age_display: str
    biological_age_display: str
    age_delta_display: str
    age_delta_abs_display: str
    delta_direction: str  # "younger" | "older" | "same"
    biomarkers: tuple[NarrativeBiomarkerInput, ...]
    flags: tuple[NarrativeFlagInput, ...]
    vi_pronoun: str = "Anh/Chị"


@dataclass(frozen=True)
class NumericToken:
    raw: str
    sign: str  # "" | "+" | "-"
    magnitude: Decimal


@dataclass(frozen=True)
class VerificationResult:
    ok: bool
    reason: str | None
    verified_numbers: tuple[str, ...]
    detail: str | None = None


@dataclass(frozen=True)
class NarrativeResult:
    text: str
    source: str  # "ollama_verified" | "template_fallback"
    model_name: str
    prompt_version: str
    input_hash: str
    verified_numbers: tuple[str, ...]
    cache_hit: bool
    fallback_reason: str | None = None


OllamaCaller = Callable[[list[dict[str, str]]], str]


def resolve_vi_pronoun(raw_sex: str | None) -> str:
    """Resolve polite Vietnamese client pronoun from lab sex code ('M'->Anh, 'F'->Chị)."""
    code = (raw_sex or "").strip().upper()
    if code == "M":
        return "Anh"
    if code == "F":
        return "Chị"
    return "Anh/Chị"


def _format_standard_value(value: float) -> str:
    """Match doctor_service._format_standard_value so every number matches the A4 sheet."""
    rounded = round(value, 2)
    if rounded.is_integer():
        return f"{rounded:.1f}" if abs(rounded) < 10 else f"{int(rounded)}"
    return f"{rounded:.2f}".rstrip("0").rstrip(".")


def build_narrative_input(record: LabRecord, lang: str | None = "vi") -> NarrativeInput:
    """Build a canonical, zero-PII clinical input payload from a READY LabRecord."""
    if (
        record.status != RecordStatus.READY.value
        or record.chronological_age is None
        or record.biological_age is None
        or record.age_delta is None
        or record.standardized_biomarkers is None
    ):
        raise ValueError(
            f"Cannot build narrative input for non-READY record (status={record.status})."
        )

    resolved_lang = normalize_lang(lang)
    labels = BIOMARKER_LABELS_VI if resolved_lang == "vi" else BIOMARKER_LABELS_EN
    flag_msg_field = "message_vi" if resolved_lang == "vi" else "message_en"

    chrono_disp = f"{record.chronological_age:.1f}"
    bio_disp = f"{record.biological_age:.1f}"

    rounded_delta = round(record.age_delta, 1)
    if abs(rounded_delta) < 0.05:
        rounded_delta = 0.0
    delta_disp = f"{rounded_delta:+.1f}" if rounded_delta != 0.0 else "0.0"
    delta_abs_disp = f"{abs(rounded_delta):.1f}"

    if rounded_delta < -0.05:
        direction = "younger"
    elif rounded_delta > 0.05:
        direction = "older"
    else:
        direction = "same"

    biomarker_inputs: list[NarrativeBiomarkerInput] = []
    std_by_key: dict[str, str] = {}
    for key in _ORDERED_BIOMARKERS:
        val_disp = _format_standard_value(record.standardized_biomarkers[key.value])
        std_by_key[key.value] = val_disp
        biomarker_inputs.append(
            NarrativeBiomarkerInput(
                key=key.value,
                label=labels[key],
                value_display=val_disp,
                unit=STANDARD_UNITS[key],
            )
        )

    raw_flags = sorted((record.flags or []), key=lambda f: str(f.get("code", "")))
    flag_inputs: list[NarrativeFlagInput] = []
    for flag in raw_flags:
        bm_key = str(flag.get("biomarker", ""))
        short_label = _SHORT_MARKER_NAMES[resolved_lang].get(bm_key, bm_key)
        val_disp = std_by_key.get(bm_key)
        if val_disp is None and flag.get("value") is not None:
            val_disp = _format_standard_value(float(flag["value"]))
        flag_inputs.append(
            NarrativeFlagInput(
                code=str(flag.get("code", "")),
                biomarker=bm_key,
                label=short_label,
                value_display=val_disp or "",
                unit=str(flag.get("unit", "")),
                message=str(flag.get(flag_msg_field, "")),
            )
        )

    return NarrativeInput(
        lang=resolved_lang,
        chronological_age_display=chrono_disp,
        biological_age_display=bio_disp,
        age_delta_display=delta_disp,
        age_delta_abs_display=delta_abs_disp,
        delta_direction=direction,
        biomarkers=tuple(biomarker_inputs),
        flags=tuple(flag_inputs),
        vi_pronoun=resolve_vi_pronoun(record.sex),
    )


def _canonical_payload_dict(payload: NarrativeInput) -> dict[str, Any]:
    data: dict[str, Any] = {
        "lang": payload.lang,
        "chronological_age": payload.chronological_age_display,
        "biological_age": payload.biological_age_display,
        "age_delta": payload.age_delta_display,
        "age_delta_abs": payload.age_delta_abs_display,
        "delta_direction": payload.delta_direction,
        "biomarkers": [
            {"key": bm.key, "value": bm.value_display, "unit": bm.unit}
            for bm in payload.biomarkers
        ],
        "flags": [
            {
                "code": fl.code,
                "biomarker": fl.biomarker,
                "value": fl.value_display,
                "unit": fl.unit,
            }
            for fl in payload.flags
        ],
    }
    if payload.lang == "vi":
        data["vi_pronoun"] = payload.vi_pronoun
    return data


def compute_input_hash(
    payload: NarrativeInput,
    *,
    model_name: str,
    prompt_version: str = PROMPT_VERSION,
) -> str:
    """Compute a deterministic SHA-256 hash from canonical clinical inputs + model + version."""
    envelope = {
        "prompt_version": prompt_version,
        "model_name": model_name,
        "input": _canonical_payload_dict(payload),
    }
    serialized = json.dumps(envelope, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def extract_numeric_tokens(text: str) -> list[NumericToken]:
    """Extract all numbers (supporting '.' and Vietnamese ',' decimals and explicit +/- signs)."""
    tokens: list[NumericToken] = []
    for match in _NUMBER_TOKEN_RE.finditer(text):
        sign = match.group(1) or ""
        raw_num = match.group(2)
        normalized = raw_num.replace(",", ".")
        try:
            magnitude = Decimal(normalized)
        except InvalidOperation:
            continue
        tokens.append(NumericToken(raw=f"{sign}{raw_num}", sign=sign, magnitude=magnitude))
    return tokens


def build_allowed_number_sets(
    payload: NarrativeInput,
) -> tuple[set[Decimal], set[Decimal], set[Decimal]]:
    """Return (allowed_unsigned, allowed_positive_signed, allowed_negative_signed) Decimals."""
    unsigned: set[Decimal] = {
        Decimal(payload.chronological_age_display),
        Decimal(payload.biological_age_display),
        Decimal(payload.age_delta_abs_display),
    }
    for bm in payload.biomarkers:
        unsigned.add(Decimal(bm.value_display))

    if any(fl.code == "elevated_crp" for fl in payload.flags):
        # Section 4.4 CRP follow-up window: "sau 2–4 tuần" / "in 2–4 weeks"
        unsigned.add(Decimal("2"))
        unsigned.add(Decimal("4"))

    delta_val = Decimal(payload.age_delta_display)
    positive_signed: set[Decimal] = {abs(delta_val)} if delta_val > 0 else set()
    negative_signed: set[Decimal] = {abs(delta_val)} if delta_val < 0 else set()
    return unsigned, positive_signed, negative_signed


def _clean_candidate_text(raw_text: str) -> str:
    text = (raw_text or "").strip()
    if len(text) >= 2 and (
        (text[0] == '"' and text[-1] == '"')
        or (text[0] == "“" and text[-1] == "”")
        or (text[0] == "'" and text[-1] == "'")
    ):
        text = text[1:-1].strip()
    return text


def verify_narrative(raw_text: str, payload: NarrativeInput) -> VerificationResult:
    """Strictly verify numeric grounding, Section 4.5 rules, safety, and 1-page A4 length."""
    text = _clean_candidate_text(raw_text)
    if not text:
        return VerificationResult(False, "empty_output", (), "Output is empty.")

    if "\n" in text or "\r" in text or _MARKDOWN_RE.search(text):
        return VerificationResult(
            False,
            "invalid_format",
            (),
            "Must be a single plain-text paragraph without newlines or markdown.",
        )

    if len(text) < MIN_NARRATIVE_CHARS or len(text) > MAX_NARRATIVE_CHARS:
        return VerificationResult(
            False,
            "length_out_of_bounds",
            (),
            f"Length {len(text)} outside [{MIN_NARRATIVE_CHARS}, {MAX_NARRATIVE_CHARS}] chars.",
        )

    if _SUPERSCRIPT_DIGIT_RE.search(text):
        return VerificationResult(
            False,
            "ungrounded_number",
            (),
            "Contains superscript digits not permitted in summary prose.",
        )

    lowered = text.lower()
    for term in FORBIDDEN_PATIENT_TERMS:
        if term in lowered:
            return VerificationResult(
                False,
                "forbidden_term",
                (),
                f"Contains forbidden patient term: '{term}'.",
            )

    for term in FORBIDDEN_DIAGNOSIS_TERMS:
        if term in lowered:
            return VerificationResult(
                False,
                "diagnostic_claim",
                (),
                f"Contains prohibited diagnostic term: '{term}'.",
            )

    if payload.lang == "vi":
        if _INFORMAL_VI_PRONOUN_RE.search(text):
            return VerificationResult(
                False,
                "tone_violation",
                (),
                "Vietnamese narrative must not use informal pronouns.",
            )
        pronoun = payload.vi_pronoun
        if pronoun == "Anh":
            if "Anh/Chị" in text or re.search(r"(?<!\w)chị(?!\w)", text, re.IGNORECASE):
                return VerificationResult(
                    False,
                    "tone_violation",
                    (),
                    "Male client narrative must address as 'Anh' (not 'Chị' or 'Anh/Chị').",
                )
            if not re.search(r"(?<!\w)Anh(?!\w)", text):
                return VerificationResult(
                    False,
                    "tone_violation",
                    (),
                    "Vietnamese narrative for male client must address as 'Anh'.",
                )
        elif pronoun == "Chị":
            if "Anh/Chị" in text or re.search(r"(?<!\w)anh(?!\w)", text, re.IGNORECASE):
                return VerificationResult(
                    False,
                    "tone_violation",
                    (),
                    "Female client narrative must address as 'Chị' (not 'Anh' or 'Anh/Chị').",
                )
            if not re.search(r"(?<!\w)Chị(?!\w)", text):
                return VerificationResult(
                    False,
                    "tone_violation",
                    (),
                    "Vietnamese narrative for female client must address as 'Chị'.",
                )
        elif "Anh/Chị" not in text:
            return VerificationResult(
                False,
                "tone_violation",
                (),
                "Vietnamese narrative must address the client as 'Anh/Chị'.",
            )
    else:
        if not _EN_SECOND_PERSON_RE.search(text):
            return VerificationResult(
                False,
                "tone_violation",
                (),
                "English narrative must address the client directly ('you'/'your').",
            )

    tokens = extract_numeric_tokens(text)
    if not tokens:
        return VerificationResult(
            False,
            "missing_required_numbers",
            (),
            "Narrative must cite the client's actual numeric results.",
        )

    allowed_unsigned, allowed_pos, allowed_neg = build_allowed_number_sets(payload)
    ungrounded: list[str] = []
    verified_unique: list[str] = []
    seen_verified: set[str] = set()
    extracted_magnitudes: set[Decimal] = set()

    for tok in tokens:
        if tok.sign == "+":
            is_valid = tok.magnitude in allowed_pos
        elif tok.sign == "-":
            is_valid = tok.magnitude in allowed_neg
        else:
            is_valid = tok.magnitude in allowed_unsigned

        if not is_valid:
            ungrounded.append(tok.raw)
        else:
            extracted_magnitudes.add(tok.magnitude)
            if tok.raw not in seen_verified:
                seen_verified.add(tok.raw)
                verified_unique.append(tok.raw)

    if ungrounded:
        return VerificationResult(
            False,
            "ungrounded_number",
            (),
            f"Ungrounded or wrong-sign number(s): {', '.join(ungrounded)}.",
        )

    bio_dec = Decimal(payload.biological_age_display)
    chrono_dec = Decimal(payload.chronological_age_display)
    if bio_dec not in extracted_magnitudes or chrono_dec not in extracted_magnitudes:
        return VerificationResult(
            False,
            "missing_required_numbers",
            (),
            (
                f"Must cite both estimated biological age ({payload.biological_age_display}) "
                f"and chronological age ({payload.chronological_age_display})."
            ),
        )

    if payload.flags:
        flag_decimals = {Decimal(fl.value_display) for fl in payload.flags if fl.value_display}
        if flag_decimals and not (flag_decimals & extracted_magnitudes):
            return VerificationResult(
                False,
                "missing_flagged_marker",
                (),
                "When clinical flags exist, narrative must cite at least one flagged marker value.",
            )

    return VerificationResult(True, None, tuple(verified_unique), None)


def _join_natural_list(items: list[str], lang: Lang) -> str:
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    conj = " và " if lang == "vi" else " and "
    if len(items) == 2:
        return f"{items[0]}{conj}{items[1]}"
    return f"{', '.join(items[:-1])}{',' if lang == 'en' else ''}{conj}{items[-1]}"


def render_fallback_narrative(payload: NarrativeInput) -> str:
    """Deterministic, 100% grounded, Section-4.5-compliant fallback narrative (VI & EN)."""
    bio = payload.biological_age_display
    chrono = payload.chronological_age_display
    diff = payload.age_delta_abs_display

    if payload.lang == "vi":
        pronoun = payload.vi_pronoun
        if payload.delta_direction == "younger":
            s1 = (
                f"Tuổi sinh học ước tính của {pronoun} là {bio} tuổi, "
                f"thấp hơn {diff} tuổi so với tuổi theo năm sinh là {chrono} tuổi."
            )
        elif payload.delta_direction == "older":
            s1 = (
                f"Tuổi sinh học ước tính của {pronoun} là {bio} tuổi, "
                f"cao hơn {diff} tuổi so với tuổi theo năm sinh là {chrono} tuổi."
            )
        else:
            s1 = (
                f"Tuổi sinh học ước tính của {pronoun} là {bio} tuổi, "
                f"tương đương tuổi theo năm sinh là {chrono} tuổi."
            )

        if payload.flags:
            marker_phrases = [
                f"{fl.label} {fl.value_display} {fl.unit}" for fl in payload.flags
            ]
            s2 = (
                f"{pronoun} nên trao đổi thêm với bác sĩ về {_join_natural_list(marker_phrases, 'vi')} "
                "để được hướng dẫn theo dõi phù hợp."
            )
        else:
            s2 = (
                f"Các chỉ số lần này chưa ghi nhận dấu hiệu cần lưu ý đặc biệt; "
                f"{pronoun} nên duy trì thói quen sinh hoạt lành mạnh và kiểm tra định kỳ."
            )
        return f"{s1} {s2}"

    # English
    if payload.delta_direction == "younger":
        s1 = (
            f"Your estimated biological age is {bio} years, "
            f"{diff} years lower than your chronological age of {chrono} years."
        )
    elif payload.delta_direction == "older":
        s1 = (
            f"Your estimated biological age is {bio} years, "
            f"{diff} years higher than your chronological age of {chrono} years."
        )
    else:
        s1 = (
            f"Your estimated biological age is {bio} years, "
            f"closely matching your chronological age of {chrono} years."
        )

    if payload.flags:
        marker_phrases = [
            f"{fl.label} ({fl.value_display} {fl.unit})" for fl in payload.flags
        ]
        s2 = (
            f"Consider discussing {_join_natural_list(marker_phrases, 'en')} "
            "with your doctor to plan appropriate follow-up."
        )
    else:
        s2 = (
            "No specific follow-up flags were triggered in this panel; "
            "please continue healthy habits and routine checkups."
        )
    return f"{s1} {s2}"


def build_ollama_messages(payload: NarrativeInput) -> list[dict[str, str]]:
    """Build zero-PII system + user messages for Ollama /api/chat."""
    allowed_strs: list[str] = [
        payload.chronological_age_display,
        payload.biological_age_display,
        payload.age_delta_abs_display,
        *(bm.value_display for bm in payload.biomarkers),
    ]
    if any(fl.code == "elevated_crp" for fl in payload.flags):
        allowed_strs.extend(["2", "4"])
    allowed_list = sorted(set(allowed_strs))

    user_data: dict[str, Any] = {
        "chronological_age_years": payload.chronological_age_display,
        "biological_age_years": payload.biological_age_display,
        "age_difference_years": payload.age_delta_display,
        "age_difference_abs_years": payload.age_delta_abs_display,
        "direction": payload.delta_direction,
        "flagged_markers": [
            {
                "label": fl.label,
                "value": fl.value_display,
                "unit": fl.unit,
                "advice": fl.message,
            }
            for fl in payload.flags
        ],
        "allowed_numbers_only": allowed_list,
    }
    if payload.lang == "vi":
        pronoun = payload.vi_pronoun
        user_data["address_as"] = pronoun

    if payload.lang == "vi":
        pronoun = payload.vi_pronoun
        system_prompt = (
            "Bạn là trợ lý y tế viết đoạn diễn giải ngắn gọn, điềm tĩnh cho khách hàng lớn tuổi "
            "trên báo cáo sức khỏe tổng quan một trang A4.\n"
            "QUY TẮC BẮT BUỘC:\n"
            "- Viết đúng một đoạn văn gồm hai câu ngắn trên MỘT dòng duy nhất, tối đa khoảng ba trăm ký tự; "
            "tuyệt đối không xuống dòng, không gạch đầu dòng, không dùng ký tự markdown.\n"
            f"- Luôn gọi khách hàng đúng nguyên văn theo trường address_as là '{pronoun}' ở mọi câu (không ghép thêm giới tính khác).\n"
            "- Dùng đơn vị 'tuổi' cho cả tuổi sinh học ước tính, tuổi theo năm sinh và mức chênh lệch.\n"
            "- Giọng nhẹ nhàng, không gây hoang mang, không chẩn đoán bệnh, không nhắc lại câu miễn trừ trách nhiệm.\n"
            "- Tuyệt đối không dùng các từ: PhenoAge, Levine, trẻ hóa, đảo ngược tuổi, chống lão hóa, anti-aging.\n"
            "- Mọi con số xuất hiện trong đoạn văn BẮT BUỘC phải có nguyên văn trong trường allowed_numbers_only "
            "của JSON đầu vào; tuyệt đối không tự cộng trừ, không làm tròn khác đi, không ghi số đếm hay ngưỡng tham chiếu.\n"
            f"- Câu đầu bắt đầu bằng 'Tuổi sinh học ước tính của {pronoun} là ...' và nêu đủ cả ba giá trị: "
            "biological_age_years, chronological_age_years và age_difference_abs_years đều kèm đơn vị 'tuổi'.\n"
            f"- Câu sau: nếu flagged_markers có dữ liệu thì nhắc các chỉ số đó kèm đúng giá trị và đơn vị, khuyên {pronoun} trao đổi với bác sĩ; "
            f"nếu flagged_markers rỗng thì ghi nhận chưa có dấu hiệu cần lưu ý đặc biệt và khuyên {pronoun} duy trì khám định kỳ."
        )
    else:
        system_prompt = (
            "You are a preventive clinic assistant writing a brief, calm summary for an adult client "
            "on a one-page A4 health report.\n"
            "STRICT RULES:\n"
            "- Write exactly one plain-text paragraph of two short English sentences, concise (under three hundred characters), "
            "with no line breaks, no bullet points, and no markdown formatting.\n"
            "- Address the reader politely as 'you'/'your'. Keep a calm, reassuring tone; never diagnose disease "
            "and do not repeat the legal disclaimer.\n"
            "- Never use the words: PhenoAge, Levine, anti-aging, reverse aging, or rejuvenate.\n"
            "- Every numeric digit in your paragraph MUST appear verbatim in allowed_numbers_only from the input JSON; "
            "do not perform arithmetic, do not re-round values, and do not write counts or reference thresholds.\n"
            "- Sentence one states the estimated biological age, chronological age, and exact difference from the JSON.\n"
            "- Sentence two: if flagged_markers is non-empty, mention those flagged markers with exact values/units and advise discussing with a doctor; "
            "if empty, note that no follow-up flags were triggered and encourage routine checkups."
        )

    user_prompt = (
        "JSON data (strictly use ONLY numbers from this JSON):\n"
        f"{json.dumps(user_data, ensure_ascii=False, sort_keys=True)}"
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def call_ollama_chat(
    *,
    base_url: str,
    model_name: str,
    messages: list[dict[str, str]],
    seed: int = 42,
    connect_timeout: float = 2.0,
    read_timeout: float = 20.0,
) -> str:
    """Call local Ollama POST /api/chat via stdlib urllib with fast TCP connect check."""
    parsed = urlparse(base_url)
    host = parsed.hostname
    if not host:
        raise OllamaUnavailableError("Invalid OLLAMA_BASE_URL host.")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)

    # Fast TCP connectivity check so offline/uninstalled host fails in milliseconds.
    try:
        with socket.create_connection((host, port), timeout=connect_timeout):
            pass
    except OSError as exc:
        raise OllamaUnavailableError(f"Ollama TCP connect failed: {type(exc).__name__}") from exc

    endpoint = f"{base_url.rstrip('/')}/api/chat"
    body = json.dumps(
        {
            "model": model_name,
            "messages": messages,
            "stream": False,
            "keep_alive": "10m",
            "options": {
                "temperature": 0,
                "top_p": 1,
                "top_k": 1,
                "seed": seed,
                "num_predict": 160,
            },
        },
        ensure_ascii=False,
    ).encode("utf-8")

    request = Request(
        endpoint,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=read_timeout) as response:
            raw_bytes = response.read()
    except HTTPError as exc:
        raise OllamaUnavailableError(f"Ollama HTTP {exc.code}") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise OllamaUnavailableError(f"Ollama request error: {type(exc).__name__}") from exc

    try:
        parsed_json = json.loads(raw_bytes.decode("utf-8"))
        content = parsed_json["message"]["content"]
    except (UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise OllamaUnavailableError("Malformed Ollama JSON response") from exc

    if not isinstance(content, str):
        raise OllamaUnavailableError("Ollama response content is not a string")
    return content


def _persist_cache_entry(
    db: Session,
    *,
    input_hash: str,
    lang: Lang,
    model_name: str,
    prompt_version: str,
    source: str,
    narrative_text: str,
    verified_numbers: tuple[str, ...],
    fallback_reason: str | None,
) -> NarrativeCache:
    """Concurrency-safe upsert (INSERT ... ON CONFLICT DO NOTHING) compatible with SAVEPOINT."""
    stmt = (
        pg_insert(NarrativeCache)
        .values(
            input_hash=input_hash,
            lang=lang,
            model_name=model_name,
            prompt_version=prompt_version,
            source=source,
            narrative_text=narrative_text,
            verified_numbers=list(verified_numbers),
            fallback_reason=fallback_reason,
        )
        .on_conflict_do_nothing(index_elements=["input_hash"])
    )
    try:
        db.execute(stmt)
        db.commit()
    except Exception:
        db.rollback()
        raise

    row = db.scalar(select(NarrativeCache).where(NarrativeCache.input_hash == input_hash))
    assert row is not None
    return row


def build_fallback_result(
    record: LabRecord,
    *,
    lang: str | None = "vi",
    model_name: str | None = None,
    fallback_reason: str = "ollama_disabled",
) -> NarrativeResult:
    """Build a deterministic fallback NarrativeResult without DB or network I/O."""
    settings = get_settings()
    resolved_model = model_name or settings.ollama_model
    payload = build_narrative_input(record, lang=lang)
    input_hash = compute_input_hash(payload, model_name=resolved_model, prompt_version=PROMPT_VERSION)
    fallback_text = render_fallback_narrative(payload)
    verification = verify_narrative(fallback_text, payload)
    return NarrativeResult(
        text=fallback_text,
        source=SOURCE_TEMPLATE_FALLBACK,
        model_name=resolved_model,
        prompt_version=PROMPT_VERSION,
        input_hash=input_hash,
        verified_numbers=verification.verified_numbers,
        cache_hit=False,
        fallback_reason=fallback_reason,
    )


def get_or_generate_narrative(
    db: Session,
    record: LabRecord,
    *,
    lang: str | None = "vi",
    settings: Settings | None = None,
    caller: OllamaCaller | None = None,
) -> NarrativeResult:
    """Return a deterministic, numerically grounded narrative for a READY LabRecord.

    Flow:
    1. Build canonical zero-PII payload and SHA-256 input hash.
    2. Check PostgreSQL narrative_cache for an exact deterministic hit.
    3. If Ollama is enabled, invoke local Ollama (with at most 1 deterministic correction retry).
    4. Strictly verify numeric grounding, Section 4.5 forbidden words, tone, and length.
    5. Cache verified AI output (or deterministic verification rejection); never permanently cache
       transient offline/unavailable errors so starting Ollama later takes effect immediately.
    """
    active_settings = settings or get_settings()
    model_name = active_settings.ollama_model
    payload = build_narrative_input(record, lang=lang)
    input_hash = compute_input_hash(payload, model_name=model_name, prompt_version=PROMPT_VERSION)
    hash_prefix = input_hash[:12]

    cached = db.scalar(select(NarrativeCache).where(NarrativeCache.input_hash == input_hash))
    if cached is not None:
        log_safe_event(
            logger,
            "narrative_resolved",
            batch_id=record.batch_id,
            record_id=record.id,
            client_code=record.client_code,
            status=record.status,
            extra={
                "lang": payload.lang,
                "source": cached.source,
                "cache_hit": True,
                "hash": hash_prefix,
            },
        )
        return NarrativeResult(
            text=cached.narrative_text,
            source=cached.source,
            model_name=cached.model_name,
            prompt_version=cached.prompt_version,
            input_hash=cached.input_hash,
            verified_numbers=tuple(cached.verified_numbers or ()),
            cache_hit=True,
            fallback_reason=cached.fallback_reason,
        )

    fallback_text = render_fallback_narrative(payload)
    fallback_check = verify_narrative(fallback_text, payload)

    if not active_settings.ollama_enabled and caller is None:
        log_safe_event(
            logger,
            "narrative_resolved",
            batch_id=record.batch_id,
            record_id=record.id,
            client_code=record.client_code,
            status=record.status,
            extra={
                "lang": payload.lang,
                "source": SOURCE_TEMPLATE_FALLBACK,
                "cache_hit": False,
                "fallback_reason": "ollama_disabled",
                "hash": hash_prefix,
            },
        )
        return NarrativeResult(
            text=fallback_text,
            source=SOURCE_TEMPLATE_FALLBACK,
            model_name=model_name,
            prompt_version=PROMPT_VERSION,
            input_hash=input_hash,
            verified_numbers=fallback_check.verified_numbers,
            cache_hit=False,
            fallback_reason="ollama_disabled",
        )

    invoke_ollama: OllamaCaller
    if caller is not None:
        invoke_ollama = caller
    else:
        def invoke_ollama(messages: list[dict[str, str]]) -> str:
            return call_ollama_chat(
                base_url=active_settings.ollama_base_url,
                model_name=model_name,
                messages=messages,
                seed=active_settings.ollama_seed,
                connect_timeout=active_settings.ollama_connect_timeout_seconds,
                read_timeout=active_settings.ollama_read_timeout_seconds,
            )

    messages = build_ollama_messages(payload)
    last_failure_reason = "ollama_unavailable"

    for attempt in range(2):
        try:
            candidate_raw = invoke_ollama(messages)
        except OllamaUnavailableError as exc:
            # Do not permanently cache transient offline/connectivity errors.
            log_safe_event(
                logger,
                "narrative_ollama_unavailable",
                batch_id=record.batch_id,
                record_id=record.id,
                client_code=record.client_code,
                status=record.status,
                extra={
                    "lang": payload.lang,
                    "error": str(exc).replace(" ", "_"),
                    "hash": hash_prefix,
                },
            )
            return NarrativeResult(
                text=fallback_text,
                source=SOURCE_TEMPLATE_FALLBACK,
                model_name=model_name,
                prompt_version=PROMPT_VERSION,
                input_hash=input_hash,
                verified_numbers=fallback_check.verified_numbers,
                cache_hit=False,
                fallback_reason="ollama_unavailable",
            )

        cleaned = _clean_candidate_text(candidate_raw)
        verification = verify_narrative(cleaned, payload)
        if verification.ok:
            stored = _persist_cache_entry(
                db,
                input_hash=input_hash,
                lang=payload.lang,
                model_name=model_name,
                prompt_version=PROMPT_VERSION,
                source=SOURCE_OLLAMA_VERIFIED,
                narrative_text=cleaned,
                verified_numbers=verification.verified_numbers,
                fallback_reason=None,
            )
            log_safe_event(
                logger,
                "narrative_resolved",
                batch_id=record.batch_id,
                record_id=record.id,
                client_code=record.client_code,
                status=record.status,
                extra={
                    "lang": payload.lang,
                    "source": stored.source,
                    "attempt": attempt + 1,
                    "cache_hit": False,
                    "hash": hash_prefix,
                },
            )
            return NarrativeResult(
                text=stored.narrative_text,
                source=stored.source,
                model_name=stored.model_name,
                prompt_version=stored.prompt_version,
                input_hash=stored.input_hash,
                verified_numbers=tuple(stored.verified_numbers or ()),
                cache_hit=False,
                fallback_reason=None,
            )

        last_failure_reason = verification.reason or "verification_failed"
        if attempt == 0:
            # One deterministic correction retry with explicit verifier feedback in matching language.
            if payload.lang == "vi":
                correction = (
                    f"Bản nháp trước chưa đạt kiểm tra ({last_failure_reason}: {verification.detail}). "
                    "Hãy viết lại thành đúng một đoạn văn trên một dòng duy nhất gồm hai câu ngắn bằng tiếng Việt, "
                    f"luôn gọi khách hàng đúng nguyên văn là '{payload.vi_pronoun}', ghi đủ cả tuổi sinh học ước tính "
                    "và tuổi theo năm sinh bằng đơn vị 'tuổi', không xuống dòng và chỉ dùng số trong allowed_numbers_only."
                )
            else:
                correction = (
                    f"Your previous draft failed validation ({last_failure_reason}: {verification.detail}). "
                    "Rewrite into one single-line plain-text paragraph of two short English sentences following every rule strictly."
                )
            messages = [
                *messages,
                {"role": "assistant", "content": cleaned},
                {"role": "user", "content": correction},
            ]

    # Both deterministic attempts failed verification -> persist deterministic fallback.
    stored = _persist_cache_entry(
        db,
        input_hash=input_hash,
        lang=payload.lang,
        model_name=model_name,
        prompt_version=PROMPT_VERSION,
        source=SOURCE_TEMPLATE_FALLBACK,
        narrative_text=fallback_text,
        verified_numbers=fallback_check.verified_numbers,
        fallback_reason=last_failure_reason,
    )
    log_safe_event(
        logger,
        "narrative_resolved",
        batch_id=record.batch_id,
        record_id=record.id,
        client_code=record.client_code,
        status=record.status,
        extra={
            "lang": payload.lang,
            "source": stored.source,
            "cache_hit": False,
            "fallback_reason": last_failure_reason,
            "hash": hash_prefix,
        },
    )
    return NarrativeResult(
        text=stored.narrative_text,
        source=stored.source,
        model_name=stored.model_name,
        prompt_version=stored.prompt_version,
        input_hash=stored.input_hash,
        verified_numbers=tuple(stored.verified_numbers or ()),
        cache_hit=False,
        fallback_reason=stored.fallback_reason,
    )
