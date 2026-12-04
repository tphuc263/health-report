from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.domain.models import BiomarkerKey

Lang = Literal["vi", "en"]


def normalize_lang(lang: str | None) -> Lang:
    """Normalize requested language code to 'vi' or 'en' (defaults to 'vi')."""
    if lang and lang.strip().lower().startswith("en"):
        return "en"
    return "vi"


BIOMARKER_EXPLANATIONS: dict[Lang, dict[BiomarkerKey, str]] = {
    "vi": {
        BiomarkerKey.ALBUMIN: "Đạm chính trong máu, phản ánh tình trạng dinh dưỡng và chức năng gan.",
        BiomarkerKey.CREATININE: "Chất thải từ cơ bắp được thận lọc ra ngoài, giúp theo dõi chức năng thận.",
        BiomarkerKey.GLUCOSE: "Mức đường trong máu lúc đói, phản ánh khả năng điều hòa đường của cơ thể.",
        BiomarkerKey.CRP: "Chỉ số phản ánh mức độ đáp ứng viêm trong cơ thể tại thời điểm lấy mẫu.",
        BiomarkerKey.LYMPH_PCT: "Tỷ lệ tế bào bạch cầu lympho tham gia bảo vệ hệ miễn dịch.",
        BiomarkerKey.MCV_FL: "Kích thước trung bình của tế bào hồng cầu, liên quan đến quá trình tạo máu.",
        BiomarkerKey.RDW_PCT: "Mức độ đồng đều về kích thước giữa các tế bào hồng cầu.",
        BiomarkerKey.ALP_U_L: "Men liên quan đến hoạt động của gan, đường mật và hệ xương.",
        BiomarkerKey.WBC_10E3_UL: "Tổng số tế bào bạch cầu giúp cơ thể phòng vệ trước tác nhân bên ngoài.",
    },
    "en": {
        BiomarkerKey.ALBUMIN: "Main blood protein reflecting nutritional status and liver function.",
        BiomarkerKey.CREATININE: "Muscle waste filtered by the kidneys, used to monitor kidney function.",
        BiomarkerKey.GLUCOSE: "Fasting blood sugar level reflecting how your body regulates glucose.",
        BiomarkerKey.CRP: "Marker reflecting inflammation levels in the body at the time of testing.",
        BiomarkerKey.LYMPH_PCT: "Share of lymphocyte white blood cells supporting immune defense.",
        BiomarkerKey.MCV_FL: "Average size of red blood cells, related to blood cell production.",
        BiomarkerKey.RDW_PCT: "How uniform your red blood cells are in size.",
        BiomarkerKey.ALP_U_L: "Enzyme associated with liver, bile duct, and bone activity.",
        BiomarkerKey.WBC_10E3_UL: "Total white blood cells helping the body defend against infections.",
    },
}


@dataclass(frozen=True)
class PatientReportCopy:
    title: str
    subtitle: str
    greeting_prefix: str
    chronological_age_label: str
    biological_age_label: str
    age_delta_label: str
    years_unit: str
    delta_younger_note: str
    delta_older_note: str
    delta_same_note: str
    biomarkers_heading: str
    col_biomarker: str
    col_value: str
    col_explanation: str
    flags_heading: str
    no_flags_message: str
    disclaimer: str
    pending_approval_banner: str
    approved_badge: str


REPORT_COPY: dict[Lang, PatientReportCopy] = {
    "vi": PatientReportCopy(
        title="Báo cáo sức khỏe tổng quan",
        subtitle="Tuổi sinh học ước tính từ xét nghiệm máu",
        greeting_prefix="Kính gửi Anh/Chị",
        chronological_age_label="Tuổi theo năm sinh",
        biological_age_label="Tuổi sinh học ước tính từ xét nghiệm máu",
        age_delta_label="Mức chênh lệch",
        years_unit="tuổi",
        delta_younger_note="Tuổi sinh học ước tính của Anh/Chị đang thấp hơn tuổi theo năm sinh.",
        delta_older_note=(
            "Tuổi sinh học ước tính của Anh/Chị đang cao hơn tuổi theo năm sinh; "
            "Anh/Chị nên trao đổi thêm với bác sĩ về lối sống và lịch theo dõi định kỳ."
        ),
        delta_same_note="Tuổi sinh học ước tính của Anh/Chị tương đương với tuổi theo năm sinh.",
        biomarkers_heading="9 chỉ số xét nghiệm máu đã sử dụng (đơn vị chuẩn)",
        col_biomarker="Chỉ số",
        col_value="Kết quả",
        col_explanation="Ý nghĩa dễ hiểu",
        flags_heading="Điều nên trao đổi với bác sĩ",
        no_flags_message=(
            "Hiện chưa ghi nhận chỉ số nào cần lưu ý đặc biệt trong danh mục theo dõi lần này. "
            "Anh/Chị nên duy trì thói quen sinh hoạt lành mạnh và kiểm tra sức khỏe định kỳ."
        ),
        disclaimer=(
            "Lưu ý: Báo cáo này chỉ mang tính thông tin tham khảo về tuổi sinh học ước tính từ "
            "xét nghiệm máu, không phải chẩn đoán bệnh và không thay thế tư vấn trực tiếp của bác sĩ."
        ),
        pending_approval_banner=(
            "Báo cáo đang chờ bác sĩ duyệt. Vui lòng chuyển sang Màn hình bác sĩ để kiểm tra và bấm Duyệt trước khi in."
        ),
        approved_badge="Đã được bác sĩ duyệt",
    ),
    "en": PatientReportCopy(
        title="Preventive Health Summary",
        subtitle="Estimated biological age from blood tests",
        greeting_prefix="Dear",
        chronological_age_label="Chronological age",
        biological_age_label="Estimated biological age from blood tests",
        age_delta_label="Difference",
        years_unit="years",
        delta_younger_note="Your estimated biological age is lower than your chronological age.",
        delta_older_note=(
            "Your estimated biological age is higher than your chronological age; "
            "consider discussing lifestyle habits and follow-up timing with your doctor."
        ),
        delta_same_note="Your estimated biological age closely matches your chronological age.",
        biomarkers_heading="9 blood test markers used (standard units)",
        col_biomarker="Marker",
        col_value="Result",
        col_explanation="What it means",
        flags_heading="Things to discuss with your doctor",
        no_flags_message=(
            "No specific follow-up flags were triggered in this summary. "
            "Please continue routine preventive checkups with your doctor."
        ),
        disclaimer=(
            "Note: This report provides informational estimates from routine blood tests only. "
            "It is not a medical diagnosis and does not replace direct advice from your doctor."
        ),
        pending_approval_banner=(
            "This report is awaiting doctor approval. Please review and approve it in the Doctor View before printing."
        ),
        approved_badge="Approved by doctor",
    ),
}
