import logging
from typing import Any


def setup_logging(level: str = "INFO") -> None:
    """Configure application logging with a clean, consistent format."""
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


def log_safe_event(
    logger: logging.Logger,
    event: str,
    *,
    batch_id: int | None = None,
    record_id: int | None = None,
    client_code: str | None = None,
    sample_date: str | None = None,
    status: str | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    """Log non-PII operational events only (never log full_name, phone, or dob)."""
    parts = [f"event={event}"]
    if batch_id is not None:
        parts.append(f"batch_id={batch_id}")
    if record_id is not None:
        parts.append(f"record_id={record_id}")
    if client_code is not None:
        parts.append(f"client_code={client_code}")
    if sample_date is not None:
        parts.append(f"sample_date={sample_date}")
    if status is not None:
        parts.append(f"status={status}")
    if extra:
        for key, value in extra.items():
            parts.append(f"{key}={value}")
    logger.info(" ".join(parts))
