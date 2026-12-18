from decimal import Decimal

import pytest

from app.labels import fmt_value, incident_values


@pytest.mark.parametrize("pollutant, measured, threshold, expected", [
    ("pm2_5", Decimal("64.79"), Decimal("50"), ("64.79 мкг/м³", "50.00 мкг/м³")),
    ("smog", Decimal("2.00"), Decimal("2.00"), ("2 забрудн. вище критичного порогу", "≥ 2 забрудн.")),
    ("smog", "3.00", "2.00", ("3 забрудн. вище критичного порогу", "≥ 2 забрудн.")),
    ("spike_pm10", Decimal("3.27"), Decimal("2"), ("×3.3 від фону", "≥ ×2 від фону")),
    ("pm10", None, Decimal("100"), ("—", "100.00")),
])
def test_incident_values(pollutant, measured, threshold, expected):
    assert incident_values(pollutant, measured, threshold) == expected


def test_fmt_value():
    assert fmt_value(None) == "—"
    assert fmt_value("1.5") == "1.50"
