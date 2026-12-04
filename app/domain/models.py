from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum


class RecordStatus(str, Enum):
    READY = "READY"
    MISSING_DATA = "MISSING_DATA"
    NEEDS_REVIEW = "NEEDS_REVIEW"

    @property
    def label_vi(self) -> str:
        return {
            RecordStatus.READY: "Sẵn sàng",
            RecordStatus.MISSING_DATA: "Thiếu dữ liệu",
            RecordStatus.NEEDS_REVIEW: "Cần kiểm tra lại",
        }[self]

    @property
    def label_en(self) -> str:
        return {
            RecordStatus.READY: "Ready",
            RecordStatus.MISSING_DATA: "Missing data",
            RecordStatus.NEEDS_REVIEW: "Needs review",
        }[self]


class BiomarkerKey(str, Enum):
    ALBUMIN = "albumin"
    CREATININE = "creatinine"
    GLUCOSE = "glucose"
    CRP = "crp"
    LYMPH_PCT = "lymph_pct"
    MCV_FL = "mcv_fl"
    RDW_PCT = "rdw_pct"
    ALP_U_L = "alp_u_l"
    WBC_10E3_UL = "wbc_10e3_ul"


STANDARD_UNITS: dict[BiomarkerKey, str] = {
    BiomarkerKey.ALBUMIN: "g/L",
    BiomarkerKey.CREATININE: "µmol/L",
    BiomarkerKey.GLUCOSE: "mmol/L",
    BiomarkerKey.CRP: "mg/L",
    BiomarkerKey.LYMPH_PCT: "%",
    BiomarkerKey.MCV_FL: "fL",
    BiomarkerKey.RDW_PCT: "%",
    BiomarkerKey.ALP_U_L: "U/L",
    BiomarkerKey.WBC_10E3_UL: "10³/µL",
}


BIOMARKER_LABELS_VI: dict[BiomarkerKey, str] = {
    BiomarkerKey.ALBUMIN: "Albumin",
    BiomarkerKey.CREATININE: "Creatinine",
    BiomarkerKey.GLUCOSE: "Đường huyết lúc đói (Glucose)",
    BiomarkerKey.CRP: "Chỉ số viêm (CRP)",
    BiomarkerKey.LYMPH_PCT: "Tỷ lệ bạch cầu lympho",
    BiomarkerKey.MCV_FL: "Thể tích trung bình hồng cầu (MCV)",
    BiomarkerKey.RDW_PCT: "Độ phân bố kích thước hồng cầu (RDW)",
    BiomarkerKey.ALP_U_L: "Phosphatase kiềm (ALP)",
    BiomarkerKey.WBC_10E3_UL: "Số lượng bạch cầu (WBC)",
}


BIOMARKER_LABELS_EN: dict[BiomarkerKey, str] = {
    BiomarkerKey.ALBUMIN: "Albumin",
    BiomarkerKey.CREATININE: "Creatinine",
    BiomarkerKey.GLUCOSE: "Fasting Glucose",
    BiomarkerKey.CRP: "C-Reactive Protein (CRP)",
    BiomarkerKey.LYMPH_PCT: "Lymphocyte Percentage",
    BiomarkerKey.MCV_FL: "Mean Corpuscular Volume (MCV)",
    BiomarkerKey.RDW_PCT: "Red Cell Distribution Width (RDW)",
    BiomarkerKey.ALP_U_L: "Alkaline Phosphatase (ALP)",
    BiomarkerKey.WBC_10E3_UL: "White Blood Cell Count (WBC)",
}


@dataclass(frozen=True)
class StandardizedBiomarkers:
    albumin: float       # g/L
    creatinine: float    # µmol/L
    glucose: float       # mmol/L
    crp: float           # mg/L
    lymph_pct: float     # %
    mcv_fl: float        # fL
    rdw_pct: float       # %
    alp_u_l: float       # U/L
    wbc_10e3_ul: float   # 10³/µL

    def as_dict(self) -> dict[BiomarkerKey, float]:
        return {
            BiomarkerKey.ALBUMIN: self.albumin,
            BiomarkerKey.CREATININE: self.creatinine,
            BiomarkerKey.GLUCOSE: self.glucose,
            BiomarkerKey.CRP: self.crp,
            BiomarkerKey.LYMPH_PCT: self.lymph_pct,
            BiomarkerKey.MCV_FL: self.mcv_fl,
            BiomarkerKey.RDW_PCT: self.rdw_pct,
            BiomarkerKey.ALP_U_L: self.alp_u_l,
            BiomarkerKey.WBC_10E3_UL: self.wbc_10e3_ul,
        }


@dataclass(frozen=True)
class RangeViolation:
    biomarker: BiomarkerKey
    value: float
    unit: str
    min_value: float
    max_value: float

    @property
    def message_vi(self) -> str:
        label = BIOMARKER_LABELS_VI[self.biomarker]
        return (
            f"{label} = {self.value:g} {self.unit} nằm ngoài miền hợp lý "
            f"({self.min_value:g}–{self.max_value:g} {self.unit})"
        )

    @property
    def message_en(self) -> str:
        label = BIOMARKER_LABELS_EN[self.biomarker]
        return (
            f"{label} = {self.value:g} {self.unit} is outside the plausible range "
            f"({self.min_value:g}–{self.max_value:g} {self.unit})"
        )


@dataclass(frozen=True)
class ClinicalFlag:
    code: str
    biomarker: BiomarkerKey
    value: float
    unit: str
    message_vi: str
    message_en: str


@dataclass(frozen=True)
class PhenoAgeResult:
    chronological_age: float
    biological_age: float
    age_delta: float
    xb: float
    mortality_score: float


@dataclass(frozen=True)
class RawLabRow:
    row_number: int
    client_code: str
    full_name: str
    phone: str
    dob: str
    sex: str
    sample_date: str
    albumin: str
    albumin_unit: str
    creatinine: str
    creatinine_unit: str
    glucose: str
    glucose_unit: str
    crp: str
    crp_unit: str
    lymph_pct: str
    mcv_fl: str
    rdw_pct: str
    alp_u_l: str
    wbc_10e3_ul: str


@dataclass(frozen=True)
class EvaluationReason:
    code: str
    message_vi: str
    message_en: str


@dataclass(frozen=True)
class RecordEvaluation:
    row: RawLabRow
    status: RecordStatus
    reasons: tuple[EvaluationReason, ...]
    parsed_dob: date | None
    parsed_sample_date: date | None
    standardized: StandardizedBiomarkers | None
    phenoage: PhenoAgeResult | None
    flags: tuple[ClinicalFlag, ...]
    partial_standardized: tuple[tuple[BiomarkerKey, float], ...] = ()
