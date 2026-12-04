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
    biological_age_short_label: str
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
    clinic_name: str
    label_client_code: str
    label_dob: str
    label_sex: str
    label_sample_date: str
    btn_back_batch: str
    btn_doctor_review: str
    btn_go_approve: str
    btn_print_pdf: str
    print_blocked_title: str
    print_blocked_detail: str
    approved_footer_prefix: str
    narrative_lead: str


REPORT_COPY: dict[Lang, PatientReportCopy] = {
    "vi": PatientReportCopy(
        title="Báo cáo sức khỏe tổng quan",
        subtitle="Tuổi sinh học ước tính từ xét nghiệm máu",
        greeting_prefix="Kính gửi Anh/Chị",
        chronological_age_label="Tuổi theo năm sinh",
        biological_age_label="Tuổi sinh học ước tính từ xét nghiệm máu",
        biological_age_short_label="Tuổi sinh học ước tính",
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
        col_explanation="Ý nghĩa",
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
        clinic_name="Phòng khám Sức khỏe Dự phòng",
        label_client_code="Mã khách",
        label_dob="Ngày sinh",
        label_sex="Giới tính",
        label_sample_date="Ngày lấy mẫu",
        btn_back_batch="← Danh sách khách",
        btn_doctor_review="Màn hình bác sĩ",
        btn_go_approve="Sang Màn hình bác sĩ để duyệt",
        btn_print_pdf="In / Lưu PDF (A4)",
        print_blocked_title="Báo cáo chưa được bác sĩ duyệt",
        print_blocked_detail="Vui lòng kiểm tra và bấm Duyệt tại Màn hình bác sĩ trước khi in phát hành cho khách hàng.",
        approved_footer_prefix="Bác sĩ đã kiểm tra và duyệt lúc",
        narrative_lead="Tóm tắt kết quả",
    ),
    "en": PatientReportCopy(
        title="Preventive Health Summary",
        subtitle="Estimated biological age from blood tests",
        greeting_prefix="Dear",
        chronological_age_label="Chronological age",
        biological_age_label="Estimated biological age from blood tests",
        biological_age_short_label="Estimated biological age",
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
        clinic_name="Preventive Health Clinic",
        label_client_code="Client ID",
        label_dob="Date of birth",
        label_sex="Sex",
        label_sample_date="Sample date",
        btn_back_batch="← Client list",
        btn_doctor_review="Doctor View",
        btn_go_approve="Go to Doctor View to Approve",
        btn_print_pdf="Print / Save PDF (A4)",
        print_blocked_title="Report awaiting doctor approval",
        print_blocked_detail="Please review and approve this record in the Doctor View before printing.",
        approved_footer_prefix="Reviewed and approved by doctor at",
        narrative_lead="Summary",
    ),
}


@dataclass(frozen=True)
class WebUICopy:
    app_title: str
    nav_upload: str
    upload_heading: str
    upload_description: str
    upload_file_label: str
    upload_file_hint: str
    upload_submit_btn: str
    upload_submitting_btn: str
    error_file_too_large: str
    error_no_file: str
    recent_batches_heading: str
    recent_batches_empty: str
    col_batch_file: str
    col_uploaded_at: str
    col_summary: str
    col_actions: str
    btn_open_batch: str
    batch_heading_prefix: str
    btn_back_upload: str
    btn_back_batch: str
    stat_total: str
    stat_ready: str
    stat_missing: str
    stat_review: str
    col_row: str
    col_client_code: str
    col_sample_date: str
    col_status: str
    col_reason: str
    col_approval: str
    reason_ready_default: str
    approval_approved: str
    approval_pending: str
    approval_na: str
    btn_doctor_view: str
    btn_inspect_record: str
    btn_patient_report: str
    btn_patient_report_preview: str
    doctor_heading: str
    doctor_formula_note: str
    patient_info_heading: str
    label_client_code: str
    label_full_name: str
    label_dob: str
    label_sex: str
    label_sample_date: str
    label_status: str
    label_chrono_age: str
    label_bio_age_doctor: str
    label_delta: str
    label_years: str
    reasons_heading: str
    flags_heading_doctor: str
    no_flags_doctor: str
    biomarker_table_heading: str
    col_biomarker: str
    col_raw_value: str
    col_std_value: str
    col_plausible_range: str
    col_marker_status: str
    marker_ok: str
    marker_out_of_range: str
    marker_flagged: str
    approval_section_heading: str
    approval_not_ready_note: str
    approval_success_banner: str
    approval_done_text: str
    doctor_note_label: str
    doctor_note_placeholder: str
    btn_approve_report: str
    btn_update_note: str
    btn_open_printable_report: str
    narrative_section_heading: str
    narrative_source_ollama: str
    narrative_source_fallback: str
    narrative_label_model: str
    narrative_label_cache: str
    narrative_cache_hit: str
    narrative_cache_miss: str
    narrative_cache_transient: str
    narrative_label_hash: str
    narrative_label_verified_numbers: str
    narrative_label_fallback_reason: str
    pagination_showing: str
    pagination_prev: str
    pagination_next: str
    pagination_page_label: str
    filter_empty_records: str
    sort_date_tooltip: str


WEB_COPY: dict[Lang, WebUICopy] = {
    "vi": WebUICopy(
        app_title="Phòng khám Sức khỏe Dự phòng",
        nav_upload="Nhập tệp CSV",
        upload_heading="Nhập tệp kết quả xét nghiệm máu (CSV)",
        upload_description=(
            "Tải lên tệp CSV từ phòng xét nghiệm để hệ thống tự động quy đổi đơn vị, "
            "kiểm tra miền hợp lý, phát hiện trùng lặp và phân loại hồ sơ sẵn sàng in báo cáo."
        ),
        upload_file_label="Chọn tệp CSV xét nghiệm",
        upload_file_hint="Định dạng .csv (UTF-8), tối đa 5 MB, gồm đầy đủ 19 cột theo mẫu phòng xét nghiệm.",
        upload_submit_btn="Nhập tệp và phân loại",
        upload_submitting_btn="Đang xử lý...",
        error_file_too_large="Tệp vượt quá dung lượng tối đa 5 MB.",
        error_no_file="Vui lòng chọn một tệp CSV hợp lệ trước khi tải lên.",
        recent_batches_heading="Các tệp kết quả đã nhập gần đây",
        recent_batches_empty="Chưa có tệp kết quả nào được tải lên.",
        col_batch_file="Tên tệp",
        col_uploaded_at="Thời gian nhập",
        col_summary="Phân loại",
        col_actions="Thao tác",
        btn_open_batch="Xem danh sách",
        batch_heading_prefix="Danh sách khách hàng",
        btn_back_upload="← Nhập tệp khác",
        btn_back_batch="← Quay lại danh sách khách",
        stat_total="Tổng số hồ sơ",
        stat_ready="Sẵn sàng",
        stat_missing="Thiếu dữ liệu",
        stat_review="Cần kiểm tra lại",
        col_row="Dòng CSV",
        col_client_code="Mã khách",
        col_sample_date="Ngày lấy mẫu",
        col_status="Trạng thái",
        col_reason="Lý do",
        col_approval="Duyệt bác sĩ",
        reason_ready_default="Đủ 9 chỉ số và nằm trong miền hợp lý.",
        approval_approved="Đã duyệt",
        approval_pending="Chờ duyệt",
        approval_na="—",
        btn_doctor_view="Xem & duyệt",
        btn_inspect_record="Kiểm tra",
        btn_patient_report="In báo cáo",
        btn_patient_report_preview="Xem trước",
        doctor_heading="Màn hình bác sĩ — Kiểm tra & Duyệt hồ sơ",
        doctor_formula_note="Công thức ước tính: PhenoAge (Levine et al., 2018), mẫu số 0,090165.",
        patient_info_heading="Thông tin khách hàng",
        label_client_code="Mã khách",
        label_full_name="Họ tên",
        label_dob="Ngày sinh",
        label_sex="Giới tính",
        label_sample_date="Ngày lấy mẫu",
        label_status="Trạng thái",
        label_chrono_age="Tuổi theo năm sinh",
        label_bio_age_doctor="Tuổi sinh học (PhenoAge)",
        label_delta="Chênh lệch",
        label_years="tuổi",
        reasons_heading="Lý do chưa sẵn sàng in báo cáo",
        flags_heading_doctor="Cảnh báo lâm sàng (Mục “Điều nên trao đổi với bác sĩ”)",
        no_flags_doctor="Không có chỉ số nào chạm ngưỡng cảnh báo.",
        biomarker_table_heading="Bảng 9 chỉ số xét nghiệm máu",
        col_biomarker="Chỉ số",
        col_raw_value="Giá trị & đơn vị gốc",
        col_std_value="Đơn vị chuẩn",
        col_plausible_range="Miền hợp lý",
        col_marker_status="Đánh giá",
        marker_ok="Hợp lệ",
        marker_out_of_range="Ngoài miền hợp lý",
        marker_flagged="Có cờ lưu ý",
        approval_section_heading="Phê duyệt của bác sĩ trước khi in",
        approval_not_ready_note=(
            "Hồ sơ này không ở trạng thái Sẵn sàng nên không thể duyệt hoặc in báo cáo. "
            "Vui lòng kiểm tra lại dữ liệu gốc với phòng xét nghiệm."
        ),
        approval_success_banner="Đã duyệt hồ sơ thành công. Báo cáo 1 trang đã sẵn sàng để mở và in PDF.",
        approval_done_text="Đã duyệt lúc",
        doctor_note_label="Ghi chú nội bộ",
        doctor_note_placeholder="Ví dụ: Đã đối chiếu đơn vị gốc, hẹn khách trao đổi thêm về đường huyết...",
        btn_approve_report="Duyệt báo cáo",
        btn_update_note="Cập nhật ghi chú",
        btn_open_printable_report="Mở báo cáo 1 trang (In PDF)",
        narrative_section_heading="Đoạn diễn giải dành cho khách hàng (AI cục bộ & Hậu kiểm số liệu)",
        narrative_source_ollama="AI cục bộ (Ollama) · Đã xác minh số liệu",
        narrative_source_fallback="Mẫu chuẩn xác định (Fallback)",
        narrative_label_model="Mô hình",
        narrative_label_cache="Bộ nhớ đệm",
        narrative_cache_hit="Khớp cache (cùng đầu vào)",
        narrative_cache_miss="Mới tạo & đã lưu cache",
        narrative_cache_transient="Chưa lưu (Fallback tạm thời)",
        narrative_label_hash="Mã băm đầu vào",
        narrative_label_verified_numbers="Số liệu đã đối chiếu khớp",
        narrative_label_fallback_reason="Lý do dùng mẫu chuẩn",
        pagination_showing="Hiển thị",
        pagination_prev="← Trang trước",
        pagination_next="Trang sau →",
        pagination_page_label="Trang",
        filter_empty_records="Không có hồ sơ nào thuộc trạng thái này.",
        sort_date_tooltip="Bấm để sắp xếp theo ngày lấy mẫu",
    ),
    "en": WebUICopy(
        app_title="Preventive Health Clinic",
        nav_upload="Upload CSV",
        upload_heading="Import Blood Lab Results (CSV)",
        upload_description=(
            "Upload a lab CSV batch to standardize units, check plausible ranges, "
            "detect duplicate conflicts, and classify records ready for one-page reports."
        ),
        upload_file_label="Select lab CSV file",
        upload_file_hint="UTF-8 .csv format, max 5 MB, containing all 19 required lab columns.",
        upload_submit_btn="Upload & Classify",
        upload_submitting_btn="Processing...",
        error_file_too_large="File exceeds the 5 MB size limit.",
        error_no_file="Please choose a valid CSV file before uploading.",
        recent_batches_heading="Recent Uploaded CSV Files",
        recent_batches_empty="No lab CSV files have been uploaded yet.",
        col_batch_file="Filename",
        col_uploaded_at="Uploaded (UTC)",
        col_summary="Summary",
        col_actions="Actions",
        btn_open_batch="Open batch",
        batch_heading_prefix="Client List",
        btn_back_upload="← Upload another file",
        btn_back_batch="← Back to client list",
        stat_total="Total records",
        stat_ready="Ready",
        stat_missing="Missing data",
        stat_review="Needs review",
        col_row="CSV Row",
        col_client_code="Client Code",
        col_sample_date="Sample Date",
        col_status="Status",
        col_reason="Reason",
        col_approval="Doctor Approval",
        reason_ready_default="All 9 biomarkers present and within plausible ranges.",
        approval_approved="Approved",
        approval_pending="Pending",
        approval_na="—",
        btn_doctor_view="Review",
        btn_inspect_record="Inspect",
        btn_patient_report="Report",
        btn_patient_report_preview="Preview",
        doctor_heading="Doctor Review & Approval",
        doctor_formula_note="Formula: PhenoAge (Levine et al., 2018), final denominator 0.090165.",
        patient_info_heading="Patient Information",
        label_client_code="Client Code",
        label_full_name="Full Name",
        label_dob="Date of Birth",
        label_sex="Sex",
        label_sample_date="Sample Date",
        label_status="Status",
        label_chrono_age="Chronological Age",
        label_bio_age_doctor="Biological Age (PhenoAge)",
        label_delta="Difference",
        label_years="years",
        reasons_heading="Reasons this record is not ready",
        flags_heading_doctor="Clinical Follow-up Flags",
        no_flags_doctor="No markers triggered a follow-up flag.",
        biomarker_table_heading="9 Blood Test Markers",
        col_biomarker="Biomarker",
        col_raw_value="Raw Value & Unit",
        col_std_value="Standardized",
        col_plausible_range="Plausible Range",
        col_marker_status="Check",
        marker_ok="OK",
        marker_out_of_range="Out of range",
        marker_flagged="Flagged",
        approval_section_heading="Doctor Approval Before Printing",
        approval_not_ready_note=(
            "This record is not in Ready status and cannot be approved or printed. "
            "Please verify the source lab data."
        ),
        approval_success_banner="Record approved. The one-page patient report is now unlocked for printing.",
        approval_done_text="Approved at",
        doctor_note_label="Internal doctor note (optional — not printed on client report)",
        doctor_note_placeholder="e.g., Verified original units, discuss fasting glucose at follow-up...",
        btn_approve_report="Approve Report",
        btn_update_note="Update Note",
        btn_open_printable_report="Open 1-Page Report (Print PDF)",
        narrative_section_heading="Client Summary Narrative (Local AI & Numeric Grounding)",
        narrative_source_ollama="Local AI (Ollama) · Numbers Verified",
        narrative_source_fallback="Deterministic Template (Fallback)",
        narrative_label_model="Model",
        narrative_label_cache="Cache",
        narrative_cache_hit="Cache hit (deterministic)",
        narrative_cache_miss="Generated & cached",
        narrative_cache_transient="Not cached (transient fallback)",
        narrative_label_hash="Input hash",
        narrative_label_verified_numbers="Verified numbers",
        narrative_label_fallback_reason="Fallback reason",
        pagination_showing="Showing",
        pagination_prev="← Previous",
        pagination_next="Next →",
        pagination_page_label="Page",
        filter_empty_records="No records match this status filter.",
        sort_date_tooltip="Click to sort by sample date",
    ),
}


_FALLBACK_REASON_LABELS: dict[Lang, dict[str, str]] = {
    "vi": {
        "ollama_unavailable": "Ollama cục bộ chưa chạy hoặc chưa tải mô hình — tự chuyển về mẫu chuẩn xác định.",
        "ollama_disabled": "Chế độ Ollama đang tắt (OLLAMA_ENABLED=false) — dùng mẫu chuẩn xác định.",
        "ungrounded_number": "Đầu ra AI chứa con số không khớp dữ liệu gốc — bộ hậu kiểm đã chặn và chuyển về mẫu chuẩn.",
        "forbidden_term": "Đầu ra AI chứa từ bị cấm theo Mục 4.5 — bộ hậu kiểm đã chặn và chuyển về mẫu chuẩn.",
        "diagnostic_claim": "Đầu ra AI chứa ngôn từ mang tính chẩn đoán bệnh — bộ hậu kiểm đã chặn.",
        "tone_violation": "Đầu ra AI chưa đúng xưng hô Anh/Chị — đã chuyển về mẫu chuẩn.",
        "length_out_of_bounds": "Đầu ra AI quá dài cho bố cục 1 trang A4 — đã chuyển về mẫu chuẩn.",
        "invalid_format": "Đầu ra AI không đúng định dạng đoạn văn thuần — đã chuyển về mẫu chuẩn.",
        "missing_required_numbers": "Đầu ra AI thiếu số liệu tuổi cốt lõi — đã chuyển về mẫu chuẩn.",
        "missing_flagged_marker": "Đầu ra AI chưa nhắc chỉ số có cờ cảnh báo — đã chuyển về mẫu chuẩn.",
        "empty_output": "Đầu ra AI trống — đã chuyển về mẫu chuẩn.",
    },
    "en": {
        "ollama_unavailable": "Local Ollama is not running or model not pulled — automatically fell back to deterministic template.",
        "ollama_disabled": "Ollama is disabled (OLLAMA_ENABLED=false) — using deterministic template.",
        "ungrounded_number": "AI output contained an ungrounded or wrong-sign number — blocked by verifier.",
        "forbidden_term": "AI output contained a Section 4.5 forbidden term — blocked by verifier.",
        "diagnostic_claim": "AI output contained diagnostic phrasing — blocked by verifier.",
        "tone_violation": "AI output did not follow required client addressing — fell back to template.",
        "length_out_of_bounds": "AI output exceeded one-page A4 length limit — fell back to template.",
        "invalid_format": "AI output contained unsupported markdown or line breaks — fell back to template.",
        "missing_required_numbers": "AI output omitted core age numbers — fell back to template.",
        "missing_flagged_marker": "AI output omitted flagged marker values — fell back to template.",
        "empty_output": "AI output was empty — fell back to template.",
    },
}


def format_fallback_reason(reason_code: str | None, lang: Lang) -> str | None:
    """Return a clear, bilingual explanation for why deterministic fallback was used."""
    if not reason_code:
        return None
    return _FALLBACK_REASON_LABELS[lang].get(reason_code, reason_code)
