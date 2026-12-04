from __future__ import annotations

from collections.abc import Callable

from app.domain.models import BiomarkerKey, STANDARD_UNITS


class UnsupportedUnitError(ValueError):
    """Raised when a biomarker unit is not in the accepted conversion table."""

    def __init__(self, biomarker: BiomarkerKey, raw_unit: str) -> None:
        self.biomarker = biomarker
        self.raw_unit = raw_unit
        super().__init__(
            f"Unsupported unit '{raw_unit}' for {biomarker.value} "
            f"(expected standard unit {STANDARD_UNITS[biomarker]})"
        )


def normalize_unit(unit: str) -> str:
    """Normalize unit string: trim whitespace, lowercase, unify micro symbols."""
    cleaned = unit.strip().lower()
    # Unify U+00B5 (MICRO SIGN) and U+03BC (GREEK SMALL LETTER MU) to ASCII 'u'
    return cleaned.replace("\u00b5", "u").replace("\u03bc", "u")


_CONVERSION_TABLE: dict[BiomarkerKey, dict[str, Callable[[float], float]]] = {
    BiomarkerKey.ALBUMIN: {
        "g/l": lambda v: v,
        "g/dl": lambda v: v * 10.0,
    },
    BiomarkerKey.CREATININE: {
        "umol/l": lambda v: v,
        "mg/dl": lambda v: v * 88.42,
    },
    BiomarkerKey.GLUCOSE: {
        "mmol/l": lambda v: v,
        "mg/dl": lambda v: v / 18.016,
    },
    BiomarkerKey.CRP: {
        "mg/l": lambda v: v,
        "mg/dl": lambda v: v * 10.0,
    },
}


def convert_to_standard_unit(biomarker: BiomarkerKey, value: float, raw_unit: str) -> float:
    """Convert a biomarker value from raw_unit into its standard unit.

    Only biomarkers with configurable units (albumin, creatinine, glucose, crp)
    require conversion; others are already in fixed standard units.
    """
    converters = _CONVERSION_TABLE.get(biomarker)
    if converters is None:
        return value

    normalized = normalize_unit(raw_unit)
    converter = converters.get(normalized)
    if converter is None:
        raise UnsupportedUnitError(biomarker=biomarker, raw_unit=raw_unit)

    return converter(value)
