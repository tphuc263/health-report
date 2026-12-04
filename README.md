# Preventive Health One-Page Report (`health-report`)

Ứng dụng web cho phòng khám sức khỏe dự phòng: nhập tệp CSV kết quả xét nghiệm máu, chuẩn hóa đơn vị, kiểm tra miền hợp lý và phát hiện xung đột dữ liệu, cung cấp **Màn hình bác sĩ** để đối chiếu & duyệt hồ sơ, và xuất **báo cáo sức khỏe một trang A4** (song ngữ Việt – Anh, cỡ chữ ≥ 12pt cho khách hàng trên 50 tuổi, in ra PDF trực tiếp từ trình duyệt).

---

## 1. Chạy ứng dụng bằng một lệnh

Yêu cầu: **Docker Desktop** (đã tích hợp `docker compose`). PostgreSQL 16 chạy sẵn trong container, không cần cài đặt thêm trên máy.

```bash
docker compose up --build
```

Sau khi khởi động:
- Giao diện web: **http://localhost:8000**
- Health check: **http://localhost:8000/health**
- Tệp CSV mẫu: [`samples/lab_batch.csv`](samples/lab_batch.csv)

Dừng dịch vụ: nhấn `Ctrl + C`, sau đó chạy:
```bash
docker compose down        # thêm -v nếu muốn xóa sạch dữ liệu PostgreSQL trong volume
```

---

## 2. Chạy kiểm thử tự động (90 tests)

Toàn bộ unit test (quy đổi đơn vị, công thức PhenoAge, miền hợp lý, cờ cảnh báo, phân loại CSV, hậu kiểm số liệu & từ cấm cho đoạn diễn giải AI) và integration test (PostgreSQL 16 cô lập bằng `SAVEPOINT`, cache `SHA-256`, HTTP routes, chống XSS, cổng duyệt bác sĩ, bảo vệ PII) chạy bằng một lệnh:

```bash
docker compose run --rm --build app pytest -v
```

---

## 3. Phạm vi tính năng đã hoàn thiện

| Nhóm | Hạng mục | Chi tiết triển khai |
| :--- | :--- | :--- |
| **Bắt buộc** | Trang nhập tệp CSV | Kiểm tra định dạng UTF-8, đủ 19 cột, giới hạn 5 MB, báo lỗi HTTP 400 rõ ràng, mô hình PRG (303) tránh gửi trùng khi F5. |
| **Bắt buộc** | Bảng danh sách khách | Hiển thị dòng CSV, mã khách, ngày lấy mẫu (hỗ trợ sắp xếp tăng/giảm), 3 trạng thái (`Sẵn sàng`, `Thiếu dữ liệu`, `Cần kiểm tra lại`) có lọc trực tiếp trên 4 thẻ thống kê, lý do chi tiết và phân trang SQL (`LIMIT/OFFSET`). |
| **Bắt buộc** | Báo cáo một trang A4 | Cỡ chữ thân cố định `12pt`, xưng *"Anh/Chị"* (đoạn diễn giải AI tự điều chỉnh *"Anh"* / *"Chị"* theo giới tính), thanh so sánh trực quan tuổi theo năm sinh vs tuổi sinh học ước tính, 9 chỉ số quy đổi về đơn vị chuẩn + giải thích ngắn, hộp *"Điều nên trao đổi với bác sĩ"* và lưu ý không phải chẩn đoán. Không chứa bất kỳ từ cấm nào (Mục 4.5). |
| **Điểm cộng** | Màn hình bác sĩ & cổng duyệt | Xem số liệu gốc ↔ đơn vị chuẩn, PhenoAge (chỉ hiển thị ở màn hình bác sĩ), các cờ cảnh báo, thẻ kiểm chứng đoạn diễn giải AI; báo cáo chỉ mở khóa in PDF sau khi bác sĩ bấm **Duyệt báo cáo** (idempotent). |
| **Điểm cộng** | Đoạn diễn giải AI cục bộ (Ollama) | Gọi mô hình cục bộ trên máy qua Ollama (`POST /api/chat`, `temperature=0`, `seed=42`, không gửi PII), tự điều chỉnh danh xưng *Anh/Chị* theo giới tính, hậu kiểm 100% con số theo dữ liệu gốc bằng `Decimal` (chặn số bịa, lệch dấu, làm tròn sai, từ cấm Mục 4.5, giới hạn độ dài 1 trang A4), cache `SHA-256` trong PostgreSQL bảo đảm cùng đầu vào luôn ra cùng đoạn văn, tự fallback tức thì nếu máy không bật Ollama. |
| **Điểm cộng** | Song ngữ Việt – Anh | Chuyển đổi VI / EN đồng bộ trên mọi màn hình và báo cáo A4 (định dạng `DD/MM/YYYY` & `GMT+7` ở VI, `YYYY-MM-DD` & `UTC` ở EN). |
| **Điểm cộng** | Đóng gói Docker + PostgreSQL | Toàn bộ ứng dụng FastAPI + PostgreSQL 16 chạy bằng một lệnh `docker compose up --build`. |

### Bật AI cục bộ với Ollama (tùy chọn — không bắt buộc khi chấm)

- **Chế độ mặc định (không cần cài Ollama):** `docker compose up --build` khởi động ngay trong vài giây. Nếu cổng `11434` trên máy host chưa bật hoặc chưa tải model, ứng dụng tự động fallback trong vài mili-giây về mẫu diễn giải chuẩn xác định (không lỗi, không chờ tải model nặng).
- **Chế độ AI cục bộ (Ollama trên máy host):**
  ```bash
  ollama serve                  # khởi động dịch vụ Ollama trên máy host (cổng 11434)
  ollama pull qwen2.5:7b        # kéo mô hình cục bộ (có thể đổi qua biến OLLAMA_MODEL)
  docker compose up --build     # app tự kết nối host.docker.internal:11434
  ```
- Trên **Màn hình bác sĩ**, thẻ **Đoạn diễn giải dành cho khách hàng** hiển thị rõ trạng thái nguồn (`AI cục bộ (Ollama) · Đã xác minh số liệu` hoặc `Mẫu chuẩn xác định`), tên model, mã băm `SHA-256`, trạng thái cache và danh sách các con số đã đối chiếu khớp.
- Có thể tùy chỉnh nhanh qua biến môi trường: `OLLAMA_ENABLED=false` (tắt gọi Ollama), `OLLAMA_MODEL=qwen2.5:3b` (đổi model nhẹ hơn), `OLLAMA_BASE_URL` (đổi endpoint).

---

## 4. Hướng dẫn kiểm thử tay & Xuất PDF A4

1. Mở **http://localhost:8000**, chọn tệp `samples/lab_batch.csv` và bấm **Nhập tệp và phân loại**.
2. Kiểm tra phân loại 8 dòng dữ liệu:
   - **Sẵn sàng (3):** `BGT-001`, `BGT-003` (CRP `0.4 mg/dL → 4.0 mg/L`), `BGT-004` (kích hoạt 3 cờ cảnh báo).
   - **Thiếu dữ liệu (1):** `BGT-006` (thiếu `rdw_pct`).
   - **Cần kiểm tra lại (4):** `BGT-002` dòng 3 & 9 (trùng mã khách + ngày lấy mẫu nhưng lệch Glucose `112` vs `118 mg/dL`), `BGT-005` (CRP `"<0.2"` không phải số), `BGT-007` (Glucose `52 mmol/L` ngoài miền `2–30 mmol/L`).
3. Có thể bấm trực tiếp 4 thẻ thống kê để lọc nhanh theo trạng thái hoặc bấm tiêu đề cột **Ngày lấy mẫu** để sắp xếp tăng/giảm.
4. Bấm **Xem & duyệt** trên từng hồ sơ `Sẵn sàng` → kiểm tra đối chiếu đơn vị gốc/chuẩn và thẻ xác minh đoạn diễn giải AI → bấm **Duyệt báo cáo**.
5. Bấm **Mở báo cáo 1 trang (In PDF)** → bấm **In / Lưu PDF (A4)** (thiết lập trình duyệt: khổ **A4 dọc**, tỷ lệ **100%**, bật **Background graphics**) để xuất báo cáo vừa gọn **1/1 trang A4**.

---

## 5. Kiến trúc & Bảo vệ thông tin cá nhân

```text
health-report/
├── app/
│   ├── core/            # Cấu hình pydantic-settings & structured PII-safe logging
│   ├── db/              # SQLAlchemy 2.0 models (LabBatch, LabRecord, NarrativeCache) & PostgreSQL engine
│   ├── domain/          # Pure Python: units, phenoage, plausible ranges/flags, CSV classifier
│   ├── services/        # Batch ingestion, Doctor review/approval, Narrative AI/verifier/cache, i18n
│   └── web/             # FastAPI server-rendered routes, Jinja2 templates, offline print CSS
├── samples/
│   └── lab_batch.csv    # Dữ liệu hư cấu của đề bài (single source of truth cho test & demo)
├── tests/
│   ├── test_domain_calculations.py
│   ├── test_csv_classifier.py
│   ├── test_db_and_services.py
│   ├── test_narrative_service.py
│   ├── test_web_routes.py
│   └── test_health.py
├── Dockerfile
├── compose.yml
├── GHI-CHU.md
└── README.md
```

- **Tách biệt tầng Domain:** Toàn bộ quy đổi đơn vị, công thức toán học và luật phân loại nằm trong `app/domain/` (thuần Python, không phụ thuộc FastAPI hay DB), giúp kiểm thử độc lập và dễ tái sử dụng.
- **Bảo vệ PII (Mục 4.6):** URL chỉ dùng `batch_id`, `client_code` (đã mã hóa URL) và `record_id`, không bao giờ chứa họ tên hay số điện thoại. Log chỉ ghi mã vận hành (`event`, `batch_id`, `record_id`, `client_code`, `status`), và prompt gửi sang Ollama chỉ chứa các con số xét nghiệm chuẩn + mã cờ + danh xưng theo giới tính (`Anh`/`Chị`), loại trừ hoàn toàn `full_name`, `phone`, `dob`, `client_code`, `sample_date`.
- **An toàn giao diện:** Jinja2 auto-escape mặc định (không dùng `| safe`), CSS thuần chạy hoàn toàn offline không phụ thuộc CDN ngoài.
- **Ghi chú vận hành:** Trong phạm vi bài tập, bảng DB được khởi tạo tự động qua `init_db()`; khi triển khai production sẽ chuyển sang quản lý schema bằng **Alembic migrations** kèm xác thực/phân quyền bác sĩ (xem thêm trong [`GHI-CHU.md`](GHI-CHU.md)).
