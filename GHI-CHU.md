# GHI CHÚ KỸ THUẬT — Báo cáo sức khỏe một trang

## 1. Các tình huống dữ liệu khó phát hiện, cách xử lý và lý do

Nguyên tắc an toàn xuyên suốt là **không bịa, không tự sửa và không suy diễn số liệu y khoa**. Khi có dấu hiệu nghi ngờ, hồ sơ bị chặn ở trạng thái `Cần kiểm tra lại`, không tính tuổi sinh học và nêu rõ nguyên nhân để bác sĩ đối chiếu lại với phòng xét nghiệm:

| Hồ sơ (Dòng CSV) | Tình huống phát hiện | Trạng thái | Cách xử lý & Lý do |
| :--- | :--- | :--- | :--- |
| **BGT-002** (dòng 3 & 9) | Trùng `(client_code, sample_date = 2026-11-21)` nhưng lệch Glucose (`112` vs `118 mg/dL`). | `Cần kiểm tra lại` (cả 2 dòng) | Không tự chọn dòng đầu/cuối hay lấy trung bình vì không thể xác định mẫu đúng; báo rõ dòng CSV (3, 9) và chỉ số xung đột. |
| **BGT-005** (dòng 6) | `crp = "<0.2"` (giá trị dưới ngưỡng phát hiện / censored, không phải số). | `Cần kiểm tra lại` | Không tự thay bằng `0.2` hay `0.1` để tránh làm sai lệch kết quả gốc và sai số hạng `ln(crp / 10)`. |
| **BGT-006** (dòng 7) | Trống `rdw_pct`. | `Thiếu dữ liệu` | Công thức cần đủ 9 chỉ số; báo đích danh chỉ số bị thiếu (`Độ phân bố kích thước hồng cầu (RDW) (rdw_pct)`). |
| **BGT-007** (dòng 8) | `glucose = 52 mmol/L`, vượt miền hợp lý (`2–30 mmol/L`). | `Cần kiểm tra lại` | Nghi nhập nhầm đơn vị `mg/dL` thành `mmol/L`. Không tự đổi đơn vị và không tính tuổi sinh học, nhưng vẫn lưu giá trị gốc để bác sĩ đối chiếu. |
| **BGT-003** (dòng 4) | `crp = 0.4 mg/dL` (đơn vị khác chuẩn). | `Sẵn sàng` (`4.0 mg/L`) | Quy đổi chuẩn hóa không phân biệt hoa/thường, trim khoảng trắng, đồng nhất `umol/L` = `µmol/L` = `μmol/L`. |

**Prepare cho unseen CSV:**
- Cùng `client_code` nhưng **khác `sample_date`**: vẫn hợp lệ (2 lần xét nghiệm khác nhau).
- Có giá trị số nhưng **trống cột đơn vị** → `Thiếu dữ liệu`; **đơn vị ngoài danh sách cho phép** → `Cần kiểm tra lại`.
- Ngày sai định dạng ISO hoặc `sample_date < dob`, mã khách chứa ký tự đặc biệt (`/`, `?`, `#`), file rỗng/thiếu cột/quá 5 MB (HTTP 400).
- **Bất biến chặn rò rỉ logic ở tầng service:** ca `NEEDS_REVIEW` như `BGT-007` vẫn giữ `standardized_biomarkers` cho Màn hình bác sĩ đối chiếu, nhưng cổng duyệt và báo cáo khách **bắt buộc kiểm tra `status == RecordStatus.READY`**, tuyệt đối không kiểm tra theo `standardized is not None`.

---

## 2. Cách kiểm tra con số tính ra là đúng

1. **Đối chiếu trực tiếp 2 mốc tham chiếu của đề (`tests/test_domain_calculations.py`):**
   - `BGT-001` (đơn vị chuẩn sẵn): tuổi `58.61`, tuổi sinh học `48.4`.
   - `BGT-002` dòng `glucose = 112 mg/dL` (quy đổi đồng thời 3 đơn vị Mỹ `g/dL`, `mg/dL` → `g/L`, `µmol/L`, `mmol/L`): tuổi `67.14`, tuổi sinh học `70.4`.
   - Xác minh chặt các điểm dễ sai: `age = (sample_date - dob).days / 365.25` không làm tròn trung gian, `ln(crp / 10)` tính bằng `mg/L`, mẫu số cuối `0.090165` (không nhầm `0.09165`), chỉ làm tròn 1 chữ số thập phân ở bước hiển thị (nhất quán trên `BGT-004`: `86.355 - 71.431 = +14.924 → +14.9`).
2. **Kiểm thử tự động toàn diện (90 tests trên PostgreSQL 16):**
   - Kiểm tra giá trị biên cho đủ 9 miền hợp lý và 4 ngưỡng cờ (kể cả `BGT-004` kích hoạt 3 cờ: Glucose `7.8`, CRP `8.0`, RDW `14.6`).
   - **Hậu kiểm số liệu & nhất quán cho AI cục bộ (Ollama):** Trích xuất mọi con số trong đoạn diễn giải (hỗ trợ cả dấu `,` tiếng Việt và khoảng `2–4` khi có cờ CRP), đối chiếu bằng `Decimal` với tập số gốc (chặn số bịa, lệch dấu, làm tròn sai hay tự trừ nhầm `86.4 - 71.4 = 15.0` thay vì `+14.9`), lọc từ cấm Mục 4.5 và giới hạn ≤ 340 ký tự để bảo toàn trang 1 A4. Kết quả đã xác minh được lưu bảng `narrative_cache` theo `SHA-256` đầu vào (`temperature=0, seed=42`, không gửi PII sang Ollama) và tự fallback xác định nếu máy không chạy Ollama.
   - Integration test trên PostgreSQL thật (cô lập bằng `SAVEPOINT` rollback) xác nhận luồng upload/duyệt/in/cache, tự động quét HTML báo cáo VI/EN bảo đảm **0 từ cấm Mục 4.5**, chống XSS, và kiểm chứng prompt Ollama lẫn log không chứa PII (`full_name`, `phone`, `dob`).

---

## 3. Cách sử dụng AI trong quá trình làm bài

- **Công cụ & quy trình kiểm soát:** Sử dụng trợ lý lập trình AI (Antigravity) theo quy trình **Plan-First kết hợp Cross-Review độc lập**. Thay vì sinh mã ồ ạt một lần, bài làm được chia thành các bước nhỏ; ở mỗi bước đều lập kế hoạch kỹ thuật, phản biện chéo kiến trúc/bảo mật trước khi viết code, chạy bộ test và tự rà diff trước khi commit.
- **3 yêu cầu (prompt) quan trọng nhất:**
  1. *Thiết kế kiến trúc phân tầng & khóa bất biến trước khi code:* yêu cầu tách `app/domain/` thuần Python khỏi FastAPI/PostgreSQL, khóa chặt toàn bộ quy tắc toán học, phân loại, bảo vệ PII và ngôn ngữ báo cáo khách hàng ngay từ đầu.
  2. *Phản biện chéo Plan & Code tầng DB/Services/Web (Bước 3–5):* yêu cầu đánh giá lỗ hổng truy vấn chéo lô (IDOR), tính idempotent khi duyệt, cô lập transaction test, mã hóa URL và quản lý nguồn dữ liệu mẫu.
  3. *Thiết kế & kiểm chứng bản in A4 cho người trên 50 tuổi (Bước 6):* xây dựng giao diện tối giản chuẩn y khoa (CSS thuần offline, cỡ chữ thân cố định `12pt`, `tabular-nums`, tương phản cao) và hiệu chỉnh từ bản in PDF thực tế đến khi ca dài nhất (`BGT-004`, 3 cờ) vừa trọn 1/1 trang A4.
- **Các lỗi quan trọng AI làm sai / chưa chặt đã phát hiện và sửa:**
  1. *Thiếu khóa phạm vi truy vấn (IDOR), ghi đè `approved_at` & fixture test xóa trực tiếp DB (Plan Bước 4):* Kế hoạch ban đầu chưa khóa chặt truy vấn theo cả `(batch_id, client_code, record_id)`, cho phép duyệt lại ghi đè thời điểm `approved_at` đầu tiên, và dự định dọn test bằng cách xóa row trực tiếp trên DB. Phát hiện ngay khi review plan → siết truy vấn đủ 3 khóa, làm `approve_record` idempotent (giữ nguyên `approved_at`), thêm `CheckConstraint` ở PostgreSQL và cô lập test bằng `SAVEPOINT` rollback.
  2. *Rò rỉ tiếng Việt sang thông báo tiếng Anh (`classifier.py`, Bước 3):* Phát hiện khi review code dòng dùng chung `"(trống)"` cho cả `diff_vi` và `diff_en` trong phát hiện trùng lặp → tách riêng `"(trống)"` / `"(empty)"` và thêm regression test.
  3. *Thiếu mã hóa URL cho `client_code` & nhân đôi dữ liệu mẫu (Bước 5):* Phát hiện `client_code` chưa `urlencode`/`urllib.parse.quote` (sẽ hỏng route nếu tệp chấm ẩn chứa `/`, `?`, `#`) và dữ liệu CSV mẫu chỉ nằm trong code test → đưa `samples/lab_batch.csv` thành nguồn duy nhất cho cả test lẫn demo và mã hóa URL toàn bộ.
  4. *Dependency regression (`httpx2` → `httpx`) & lỗi thực tế khi chạy Ollama cục bộ (`qwen2.5:7b`):* AI từng tự đổi `httpx2` sang `httpx` trong `pyproject.toml` gây `StarletteDeprecationWarning` (đã đồng bộ lại `httpx2`, đạt 0 warning); khi chạy thật `qwen2.5:7b`, phát hiện `Decimal("70").normalize()` sinh `"7E+1"` trong prompt và mô hình viết nhầm đại từ `"Anh/Cô"` thay vì `"Anh/Chị"` do hiệu ứng cấm tiêu cực → đã chuyển sang danh sách số chuẩn trực tiếp, hướng dẫn khẳng định `address_as: "Anh/Chị"` và khóa regex chặn `"Anh/Cô"`, giúp 6/6 ca mẫu (VI & EN) đạt `ollama_verified`.
- **Dữ liệu đưa vào công cụ AI:** Chỉ đưa đề bài (`Bai tap thuc hanh vong 2.pdf`), dữ liệu hư cấu `lab_batch.csv`, mã nguồn dự án và ảnh chụp màn hình chạy trên dữ liệu hư cấu; không đưa bất kỳ dữ liệu bệnh nhân thật hay khóa bí mật nào.

---

## 4. Nếu có thêm một ngày, sẽ làm gì tiếp

1. **Tài khoản, phân quyền (Auth/RBAC), bảo mật & triển khai thực tế (Deployment):** Bổ sung đăng nhập và phân quyền theo vai trò phòng khám (`staff` nhập CSV, `doctor` kiểm tra & ký duyệt có ghi nhận `approved_by` + audit log), bảo vệ CSRF cho các form POST, mã hóa HTTPS (TLS) và mã hóa cột PII ở tầng lưu trữ, chuyển sang **Alembic migrations** thay cho `create_all`, và triển khai cloud kèm sao lưu PostgreSQL tự động.
2. **Tách hoàn toàn Domain Codes khỏi tầng i18n:** Hiện tại `app/domain/models.py` còn giữ cặp nhãn VI/EN để gọn trong thời lượng 3–4 giờ; bước tiếp theo sẽ chuyển `reasons` và `flags` sang mã có cấu trúc (`code`, `params`) để `app/services/i18n.py` chịu trách nhiệm 100% đa ngôn ngữ và phục vụ thống kê chất lượng dữ liệu đầu vào.
3. **CI/CD & Kiểm thử hồi quy bản in PDF tự động:** Cấu hình GitHub Actions chạy `pytest` cùng headless Chromium (Playwright) tự động xuất PDF các ca biên (kể cả ca kích hoạt đủ 4 cờ ở cả VI/EN) để xác nhận tổng số trang luôn bằng đúng `1`.
