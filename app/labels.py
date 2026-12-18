"""Зрозумілі українські назви для листів і звітів (CSV/PDF).

У базі зберігаються технічні коди (pm2_5, smog, spike_pm10, moderate).
Тут — як їх показувати людям.
"""

from decimal import Decimal

UNIT = "мкг/м³"

POLLUTANT_NAMES = {
    "pm2_5": "PM2.5 (дрібнодисперсний пил)",
    "pm10": "PM10 (пил)",
    "no2": "NO₂ (діоксид азоту)",
    "o3": "O₃ (озон)",
    "co": "CO (чадний газ)",
    "smog": "Смог",
    "spike_pm2_5": "Аномальний стрибок PM2.5",
    "spike_pm10": "Аномальний стрибок PM10",
}

HAZARD_NAMES = {
    "good": "добре",
    "moderate": "помірно",
    "unhealthy": "шкідливо",
    "hazardous": "небезпечно",
}


def pollutant_name(code: str) -> str:
    return POLLUTANT_NAMES.get(code, code)


def hazard_name(code: str | None) -> str:
    return HAZARD_NAMES.get(code or "", "—")


def _num(value) -> Decimal | None:
    """Decimal з будь-якого числа чи рядка (ще не збережений об'єкт ORM може
    містити рядок)."""
    return None if value is None else Decimal(str(value))


def fmt_value(value: Decimal | None) -> str:
    return "—" if value is None else f"{_num(value):.2f}"


def incident_values(pollutant: str, measured: Decimal, threshold: Decimal) -> tuple[str, str]:
    """Текст «значення» і «поріг» інциденту з урахуванням його типу.

    - smog: кількість забруднювачів вище критичного порогу;
    - spike_*: у скільки разів значення перевищило фон (ковзне середнє);
    - інше: концентрація в мкг/м³.
    """
    measured, threshold = _num(measured), _num(threshold)
    if measured is None or threshold is None:
        return fmt_value(measured), fmt_value(threshold)
    if pollutant == "smog":
        return f"{int(measured)} забрудн. вище критичного порогу", f"≥ {int(threshold)} забрудн."
    if pollutant.startswith("spike_"):
        return f"×{measured:.1f} від фону", f"≥ ×{threshold:.0f} від фону"
    return f"{measured:.2f} {UNIT}", f"{threshold:.2f} {UNIT}"
