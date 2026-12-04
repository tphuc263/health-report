from __future__ import annotations

import csv
import io

from app.domain.models import RawLabRow

REQUIRED_COLUMNS: tuple[str, ...] = (
    "client_code",
    "full_name",
    "phone",
    "dob",
    "sex",
    "sample_date",
    "albumin",
    "albumin_unit",
    "creatinine",
    "creatinine_unit",
    "glucose",
    "glucose_unit",
    "crp",
    "crp_unit",
    "lymph_pct",
    "mcv_fl",
    "rdw_pct",
    "alp_u_l",
    "wbc_10e3_ul",
)


class InvalidCSVError(ValueError):
    """Raised when an uploaded CSV file fails structural validation."""

    def __init__(
        self,
        code: str,
        message_vi: str,
        message_en: str,
        missing_columns: tuple[str, ...] = (),
    ) -> None:
        self.code = code
        self.message_vi = message_vi
        self.message_en = message_en
        self.missing_columns = missing_columns
        super().__init__(message_en)


def parse_lab_csv(content: bytes | str) -> list[RawLabRow]:
    """Parse and validate a lab batch CSV into RawLabRow entries.

    Handles UTF-8 with optional BOM, trims surrounding whitespace on headers
    and cell values, skips completely blank lines, and enforces all 19 required
    column headers.
    """
    if isinstance(content, bytes):
        if not content.strip():
            raise InvalidCSVError(
                code="empty_file",
                message_vi="Tệp CSV rỗng. Vui lòng chọn tệp dữ liệu xét nghiệm hợp lệ.",
                message_en="The uploaded CSV file is empty.",
            )
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise InvalidCSVError(
                code="invalid_encoding",
                message_vi="Không thể đọc tệp CSV (yêu cầu mã hóa UTF-8).",
                message_en="Unable to decode CSV file as UTF-8.",
            ) from exc
    else:
        text = content.lstrip("\ufeff")
        if not text.strip():
            raise InvalidCSVError(
                code="empty_file",
                message_vi="Tệp CSV rỗng. Vui lòng chọn tệp dữ liệu xét nghiệm hợp lệ.",
                message_en="The uploaded CSV file is empty.",
            )

    stream = io.StringIO(text, newline="")
    reader = csv.DictReader(stream)

    if not reader.fieldnames:
        raise InvalidCSVError(
            code="missing_header",
            message_vi="Tệp CSV không có dòng tiêu đề cột.",
            message_en="The CSV file has no header row.",
        )

    # Normalize header names by stripping whitespace and lowercasing
    normalized_fieldnames = [
        name.strip().lower() if name is not None else "" for name in reader.fieldnames
    ]
    reader.fieldnames = normalized_fieldnames

    present_columns = set(normalized_fieldnames)
    missing = tuple(col for col in REQUIRED_COLUMNS if col not in present_columns)
    if missing:
        missing_str = ", ".join(missing)
        raise InvalidCSVError(
            code="missing_columns",
            message_vi=f"Tệp CSV thiếu các cột bắt buộc: {missing_str}.",
            message_en=f"CSV is missing required columns: {missing_str}.",
            missing_columns=missing,
        )

    rows: list[RawLabRow] = []
    for row_number, raw in enumerate(reader, start=2):
        # Skip completely blank lines
        if all((v is None or str(v).strip() == "") for v in raw.values()):
            continue

        def cell(col: str) -> str:
            val = raw.get(col)
            return "" if val is None else str(val).strip()

        rows.append(
            RawLabRow(
                row_number=row_number,
                client_code=cell("client_code"),
                full_name=cell("full_name"),
                phone=cell("phone"),
                dob=cell("dob"),
                sex=cell("sex"),
                sample_date=cell("sample_date"),
                albumin=cell("albumin"),
                albumin_unit=cell("albumin_unit"),
                creatinine=cell("creatinine"),
                creatinine_unit=cell("creatinine_unit"),
                glucose=cell("glucose"),
                glucose_unit=cell("glucose_unit"),
                crp=cell("crp"),
                crp_unit=cell("crp_unit"),
                lymph_pct=cell("lymph_pct"),
                mcv_fl=cell("mcv_fl"),
                rdw_pct=cell("rdw_pct"),
                alp_u_l=cell("alp_u_l"),
                wbc_10e3_ul=cell("wbc_10e3_ul"),
            )
        )

    if not rows:
        raise InvalidCSVError(
            code="no_rows",
            message_vi="Tệp CSV chỉ có dòng tiêu đề và không có dữ liệu khách hàng nào.",
            message_en="The CSV file contains a header row but no patient records.",
        )

    return rows
