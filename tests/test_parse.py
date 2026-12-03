from custom_components.vivawest.coordinator import (
    latest_record,
    parse_reading_date,
    period_key,
    to_float,
)


def test_latest_by_period():
    recs = [
        {"jahr": "2026", "monat": "2", "v": 1},
        {"jahr": 2025, "monat": 12, "v": 2},
        {"jahr": 2026, "monat": 10, "v": 0},
        {"jahr": 2026, "monat": 11, "v": None},
    ]
    assert latest_record(recs)["monat"] == 11
    # jüngster Monat MIT Wert – 0 zählt als Wert
    assert latest_record(recs, "v")["monat"] == 10
    assert latest_record([]) is None and latest_record(None) is None
    assert period_key({"ablesedatum": "31.01.2026"}) == (2026, 1)


def test_parsers():
    assert to_float("1.234,5") == 1234.5
    assert to_float("12.5") == 12.5
    assert to_float(None) is None and to_float("x") is None
    assert parse_reading_date("2026-11-30T10:00:00Z").isoformat() == "2026-11-30T10:00:00+00:00"
    assert parse_reading_date("30.11.2026").day == 30
    assert parse_reading_date(1764460800000).year == 2025
    assert parse_reading_date("") is None
