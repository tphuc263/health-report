from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.domain.csv_ingestion import InvalidCSVError
from app.domain.models import RecordStatus
from app.services.batch_service import (
    DEFAULT_PAGE_SIZE,
    get_batch_records_page,
    get_record,
    ingest_csv_batch,
    list_batches,
)
from app.services.doctor_service import (
    RecordNotFoundError,
    RecordNotReadyError,
    approve_record,
    build_doctor_view,
    build_patient_report_view,
    format_date_display,
)
from app.services.i18n import WEB_COPY, normalize_lang
from app.services.narrative_service import get_or_generate_narrative

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

_VN_TZ = timezone(timedelta(hours=7))


def _format_dt(dt: datetime | None, lang: str = "vi") -> str:
    if dt is None:
        return "—"
    aware = dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    if lang == "vi":
        return aware.astimezone(_VN_TZ).strftime("%d/%m/%Y %H:%M (GMT+7)")
    return aware.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


templates.env.filters["format_dt"] = _format_dt

MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB
_MISSING_CLIENT_SLUG = "_missing"

router = APIRouter(tags=["web"])


def _resolve_client_code(client_code: str) -> str:
    return "" if client_code == _MISSING_CLIENT_SLUG else client_code


def _base_context(request: Request, lang: str | None) -> dict[str, Any]:
    resolved_lang = normalize_lang(lang)
    return {
        "request": request,
        "lang": resolved_lang,
        "ui": WEB_COPY[resolved_lang],
        "current_path": request.url.path,
    }


@router.get("/", response_class=HTMLResponse)
def upload_page(
    request: Request,
    lang: str | None = Query(default="vi"),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    ctx = _base_context(request, lang)
    ctx["batches"] = list_batches(db, limit=15)
    ctx["error_message"] = None
    return templates.TemplateResponse(request, "upload.html", ctx)


@router.post("/batches/upload", response_class=HTMLResponse)
async def upload_csv_batch(
    request: Request,
    file: UploadFile = File(...),
    lang: str | None = Form(default="vi"),
    db: Session = Depends(get_db),
) -> Any:
    ctx = _base_context(request, lang)
    resolved_lang = ctx["lang"]
    ui = ctx["ui"]

    if not file.filename:
        ctx["batches"] = list_batches(db, limit=15)
        ctx["error_message"] = ui.error_no_file
        return templates.TemplateResponse(request, "upload.html", ctx, status_code=400)

    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        ctx["batches"] = list_batches(db, limit=15)
        ctx["error_message"] = ui.error_file_too_large
        return templates.TemplateResponse(request, "upload.html", ctx, status_code=400)

    try:
        batch = ingest_csv_batch(db, file.filename, content)
    except InvalidCSVError as exc:
        ctx["batches"] = list_batches(db, limit=15)
        ctx["error_message"] = exc.message_vi if resolved_lang == "vi" else exc.message_en
        return templates.TemplateResponse(request, "upload.html", ctx, status_code=400)

    return RedirectResponse(
        url=f"/batches/{batch.id}?lang={resolved_lang}",
        status_code=303,
    )


@router.get("/batches/{batch_id}", response_class=HTMLResponse)
def batch_detail_page(
    request: Request,
    batch_id: int,
    lang: str | None = Query(default="vi"),
    status: str | None = Query(default=None),
    sort: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=100),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    page_data = get_batch_records_page(
        db,
        batch_id,
        status=status,
        sort=sort,
        page=page,
        page_size=page_size,
    )
    if page_data is None:
        raise HTTPException(status_code=404, detail="Batch not found")

    batch = page_data.batch
    ctx = _base_context(request, lang)
    resolved_lang = ctx["lang"]
    reason_key = "message_vi" if resolved_lang == "vi" else "message_en"

    rows_view = []
    for rec in page_data.records:
        status_enum = RecordStatus(rec.status)
        rows_view.append(
            {
                "id": rec.id,
                "row_number": rec.row_number,
                "client_code": rec.client_code,
                "sample_date": format_date_display(rec.sample_date_raw, resolved_lang),
                "status": rec.status,
                "status_label": (
                    status_enum.label_vi if resolved_lang == "vi" else status_enum.label_en
                ),
                "reasons": [r.get(reason_key, "") for r in (rec.reasons or [])],
                "is_ready": status_enum == RecordStatus.READY,
                "is_approved": rec.is_approved,
                "flag_count": len(rec.flags or []),
            }
        )

    def _batch_url(
        *,
        target_status: str | None = page_data.status_filter,
        target_sort: str = page_data.sort_key,
        target_page: int = 1,
    ) -> str:
        params: dict[str, Any] = {"lang": resolved_lang}
        if target_status:
            params["status"] = target_status
        if target_sort and target_sort != "row_asc":
            params["sort"] = target_sort
        if target_page > 1:
            params["page"] = target_page
        if page_data.page_size != DEFAULT_PAGE_SIZE:
            params["page_size"] = page_data.page_size
        return f"/batches/{batch.id}?{urlencode(params)}"

    next_date_sort = {
        "row_asc": "date_desc",
        "date_desc": "date_asc",
        "date_asc": "row_asc",
    }[page_data.sort_key]

    extra_params: dict[str, Any] = {}
    if page_data.status_filter:
        extra_params["status"] = page_data.status_filter
    if page_data.sort_key != "row_asc":
        extra_params["sort"] = page_data.sort_key
    if page_data.page > 1:
        extra_params["page"] = page_data.page
    if page_data.page_size != DEFAULT_PAGE_SIZE:
        extra_params["page_size"] = page_data.page_size

    start_item = (
        (page_data.page - 1) * page_data.page_size + 1 if page_data.total_matching > 0 else 0
    )
    end_item = (
        start_item + len(rows_view) - 1 if page_data.total_matching > 0 else 0
    )

    ctx["batch"] = batch
    ctx["records"] = rows_view
    ctx["active_status"] = page_data.status_filter
    ctx["active_sort"] = page_data.sort_key
    ctx["filter_urls"] = {
        "ALL": _batch_url(target_status=None, target_page=1),
        "READY": _batch_url(target_status=RecordStatus.READY.value, target_page=1),
        "MISSING_DATA": _batch_url(target_status=RecordStatus.MISSING_DATA.value, target_page=1),
        "NEEDS_REVIEW": _batch_url(target_status=RecordStatus.NEEDS_REVIEW.value, target_page=1),
    }
    ctx["date_sort_url"] = _batch_url(target_sort=next_date_sort, target_page=1)
    ctx["pagination"] = {
        "page": page_data.page,
        "total_pages": page_data.total_pages,
        "total_matching": page_data.total_matching,
        "start_item": start_item,
        "end_item": end_item,
        "has_prev": page_data.page > 1,
        "has_next": page_data.page < page_data.total_pages,
        "prev_url": _batch_url(target_page=max(1, page_data.page - 1)),
        "next_url": _batch_url(target_page=min(page_data.total_pages, page_data.page + 1)),
    }
    ctx["extra_query"] = urlencode(extra_params)
    return templates.TemplateResponse(request, "batch_detail.html", ctx)


@router.get(
    "/batches/{batch_id}/clients/{client_code}/{record_id}/doctor",
    response_class=HTMLResponse,
)
def doctor_review_page(
    request: Request,
    batch_id: int,
    client_code: str,
    record_id: int,
    lang: str | None = Query(default="vi"),
    approved: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    resolved_code = _resolve_client_code(client_code)
    record = get_record(db, batch_id=batch_id, record_id=record_id, client_code=resolved_code)
    if record is None:
        raise HTTPException(status_code=404, detail="Record not found")

    ctx = _base_context(request, lang)
    narrative = (
        get_or_generate_narrative(db, record, lang=ctx["lang"])
        if record.status == RecordStatus.READY.value
        else None
    )
    ctx["view"] = build_doctor_view(record, lang=ctx["lang"], narrative=narrative)
    ctx["just_approved"] = approved == 1
    ctx["extra_query"] = "approved=1" if approved == 1 else ""
    return templates.TemplateResponse(request, "doctor_review.html", ctx)


@router.post("/batches/{batch_id}/clients/{client_code}/{record_id}/approve")
def approve_record_action(
    batch_id: int,
    client_code: str,
    record_id: int,
    doctor_note: str | None = Form(default=None),
    lang: str | None = Form(default="vi"),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    resolved_lang = normalize_lang(lang)
    resolved_code = _resolve_client_code(client_code)
    try:
        approve_record(
            db,
            batch_id=batch_id,
            record_id=record_id,
            client_code=resolved_code,
            doctor_note=doctor_note,
        )
    except RecordNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Record not found") from exc
    except RecordNotReadyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    encoded_code = quote(client_code, safe="")
    return RedirectResponse(
        url=(
            f"/batches/{batch_id}/clients/{encoded_code}/{record_id}/doctor"
            f"?lang={resolved_lang}&approved=1"
        ),
        status_code=303,
    )


@router.get(
    "/batches/{batch_id}/clients/{client_code}/{record_id}/report",
    response_class=HTMLResponse,
)
def patient_report_page(
    request: Request,
    batch_id: int,
    client_code: str,
    record_id: int,
    lang: str | None = Query(default="vi"),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    resolved_code = _resolve_client_code(client_code)
    record = get_record(db, batch_id=batch_id, record_id=record_id, client_code=resolved_code)
    if record is None:
        raise HTTPException(status_code=404, detail="Record not found")

    resolved_lang = normalize_lang(lang)
    try:
        narrative = (
            get_or_generate_narrative(db, record, lang=resolved_lang)
            if record.status == RecordStatus.READY.value
            else None
        )
        report_view = build_patient_report_view(record, lang=resolved_lang, narrative=narrative)
    except RecordNotReadyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return templates.TemplateResponse(
        request,
        "report.html",
        {
            "request": request,
            "lang": resolved_lang,
            "view": report_view,
            "current_path": request.url.path,
        },
    )
