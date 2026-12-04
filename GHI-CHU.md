# GHI CHÚ KỸ THUẬT — Báo cáo sức khỏe một trang

## 1. Tình huống dữ liệu khó, cách xử lý và lý do

Nguyên tắc: **không bịa, không tự sửa số liệu**. Hồ sơ nghi ngờ bị đưa về `Cần kiểm tra lại`, không tính tuổi sinh học, chặn duyệt/in và nêu rõ lý do để bác sĩ đối chiếu lại với phòng lab:

| Mã khách | Tình huống phát hiện | Trạng thái | Cách xử lý & Lý do |
| :--- | :--- | :--- | :--- |
| **BGT-002** | Trùng ngày `2026-11-21` nhưng lệch Glucose (`112` vs `118 mg/dL`). | `Cần kiểm tra lại` | Chặn cả 2 dòng, ghi rõ số dòng CSV & chỉ số lệch; không tự chọn hay lấy trung bình. |
| **BGT-005** | `crp = "<0.2"` (dưới ngưỡng đo, không phải số). | `Cần kiểm tra lại` | Không thay bằng `0.2`/`0.1` để tránh làm sai số gốc và số hạng `ln(crp / 10)`. |
| **BGT-006** | Trống `rdw_pct`. | `Thiếu dữ liệu` | Công thức cần đủ 9 chỉ số; báo đích danh chỉ số bị thiếu. |
| **BGT-007** | `glucose = 52 mmol/L`, ngoài miền `2–30`. | `Cần kiểm tra lại` | Nghi nhập nhầm từ `mg/dL`; không tự đổi đơn vị, vẫn giữ số gốc cho bác sĩ xem. |
| **BGT-003** | `crp = 0.4 mg/dL` (khác đơn vị chuẩn). | `Sẵn sàng` | Quy đổi chuẩn sang `4.0 mg/L`; không phân biệt hoa/thường, đồng nhất `umol/L` = `µmol/L`. |

**Tệp chấm ẩn (unseen CSV):** Hỗ trợ cùng mã khách nhưng khác ngày lấy mẫu (hợp lệ), trống đơn vị (`Thiếu dữ liệu`), đơn vị lạ hoặc ngày sai/`sample_date < dob` (`Cần kiểm tra lại`), header hoa/thường, mã khách rỗng (`_missing`) hay có ký tự đặc biệt (`/`, `?`, `#`), giới hạn 5 MB (HTTP 400).

## 2. Cách kiểm tra con số tính ra là đúng

1. **Đối chiếu 2 mốc của đề qua unit test ở tầng `app/domain/` (`tests/test_domain_calculations.py`):**
   - `BGT-001` (đơn vị chuẩn): tuổi `58.61`, tuổi sinh học `48.4` (khớp cả trên UI lẫn test).
   - `BGT-002` dòng `glucose = 112 mg/dL` (bị chặn trên UI do trùng lặp nên kiểm chứng trực tiếp bằng unit test gọi hàm quy đổi đơn vị + công thức): tuổi `67.14`, tuổi sinh học `70.4`.
   - Kiểm tra chặt các điểm dễ sai: `age = (sample_date - dob).days / 365.25` không làm tròn trước khi tính, `ln(crp / 10)` theo `mg/L`, mẫu số `0.090165`, chỉ làm tròn 1 chữ số thập phân khi hiển thị (`BGT-004`: `+14.9`).
2. **Kiểm thử tự động (90 tests trên PostgreSQL 16 dùng `SAVEPOINT` rollback):**
   - Bao phủ biên 9 miền hợp lý, 4 cờ lâm sàng, phân loại CSV, lọc/sắp xếp/phân trang SQL, cổng duyệt bác sĩ (idempotent), chống XSS, 0 từ cấm Mục 4.5 và 0 PII trong URL/log.
   - **Kiểm soát AI cục bộ (Ollama `qwen2.5:7b`):** Mọi con số AI sinh ra được trích xuất và đối chiếu bằng `Decimal` với số liệu báo cáo (chặn số bịa, sai dấu, làm tròn sai, từ cấm Mục 4.5, giới hạn ≤ 340 ký tự giữ 1 trang A4). Kết quả đạt chuẩn được cache trong PostgreSQL theo `SHA-256` đầu vào (`temperature=0, seed=42`) để cùng đầu vào luôn ra cùng đoạn văn, và tự fallback tức thì nếu máy không chạy Ollama.

## 3. Cách sử dụng AI

- **Công cụ:** **Antigravity** (model **Gemini 4 Neon**) theo quy trình lập kế hoạch (`/plan`) → phản biện → code từng bước → chạy test & tự kiểm `git diff`; và **Ollama (`qwen2.5:7b`)** chạy cục bộ cho đoạn diễn giải trong sản phẩm.
- **3 yêu cầu (prompt) quan trọng nhất:**
  1. Tách tầng `app/domain/` thuần Python khỏi FastAPI/DB, khóa chặt công thức, luật phân loại, PII và quy tắc ngôn ngữ Mục 4.5 ngay từ đầu.
  2. Phản biện bảo mật tầng DB/Web: chặn truy vấn chéo lô (IDOR), duyệt idempotent, cô lập test bằng `SAVEPOINT` và mã hóa URL.
  3. Thiết kế báo cáo 1 trang A4 (`12pt`, vừa khít cho `BGT-004` 3 cờ) và tích hợp Ollama cục bộ có hậu kiểm số liệu + cache `SHA-256` + fallback an toàn khi máy người chấm không cài Ollama.
- **Lỗi AI làm sai đã phát hiện và sửa:**
  1. *Plan ban đầu thiếu khóa `batch_id`/`client_code` (dễ IDOR) và ghi đè `approved_at` khi duyệt lại:* phát hiện khi review plan → khóa đủ 3 khóa truy vấn và giữ nguyên mốc `approved_at` đầu tiên.
  2. *Rò chữ `"(trống)"` tiếng Việt sang bản EN (`classifier.py`) & quên `urlencode` cho `client_code`:* phát hiện khi rà code → tách `"(empty)"` và mã hóa URL toàn bộ.
  3. *Lỗi khi chạy `pytest` và `qwen2.5:7b` thật:* AI từng đổi `httpx2 → httpx` gây warning (đã khôi phục đạt 0 warning); khi chạy thật `qwen2.5:7b`, phát hiện `Decimal("70").normalize()` sinh `"7E+1"` trong prompt và model viết nhầm `"Anh/Cô"` thay vì `"Anh/Chị"` → truyền chuỗi số hiển thị trực tiếp và gán danh xưng theo giới tính (`M → Anh`, `F → Chị`, khác → `Anh/Chị`), giúp 6/6 ca mẫu (VI & EN) đạt `ollama_verified`.
- **Dữ liệu đưa vào từng công cụ:**
  - *Antigravity (Gemini 4 Neon):* Chỉ đưa đề bài PDF, dữ liệu hư cấu `lab_batch.csv`, mã nguồn dự án và ảnh giao diện trên dữ liệu hư cấu (0 dữ liệu thật, 0 secret).
  - *Ollama `qwen2.5:7b` (cục bộ):* Chỉ gửi JSON gồm tuổi/tuổi sinh học/chênh lệch, 9 chỉ số chuẩn, cờ cảnh báo và danh xưng (`Anh`/`Chị`); **không gửi `full_name`, `phone`, `dob`, `client_code`, `sample_date`**.

## 4. Nếu có thêm một ngày

1. **Tối ưu trải nghiệm người dùng:** Cho phép xóa lô CSV đã nhập, tải lên nhiều tệp cùng lúc (multi-upload), tìm kiếm nhanh theo mã khách và lọc thêm theo trạng thái duyệt bác sĩ.
2. **Bảo mật & triển khai production:** Đăng nhập phân quyền (`staff` / `doctor`, lưu `approved_by` + audit log), chống CSRF, bật HTTPS/TLS, mã hóa cột PII và dùng **Alembic migrations** thay cho `create_all`.
3. **CI/CD & kiểm thử bản in tự động:** GitHub Actions chạy `pytest` kèm headless Chromium kiểm tra tự động mọi ca biên (kể cả ca 4 cờ VI/EN) luôn xuất đúng `1` trang A4.
