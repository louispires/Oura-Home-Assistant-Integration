"""Hourly series and calendar events derived from Oura payloads."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.oura.api import OuraApiClient
from custom_components.oura.history import build_history

UTC = timezone.utc


def _at(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _series(history, name):
    return next(s for s in [*history.means, *history.sums] if s.series == name)


def _events(history, kind):
    return [e for e in history.events if e.kind == kind]


def _battery(*samples, coverage="2026-12-17T00:00:00+01:00"):
    return {
        "ring_battery_level": {
            "coverage_start": _at(coverage),
            "data": [
                {"timestamp": ts, "charging": c, "in_charger": i, "level": level}
                for ts, c, i, level in samples
            ],
        }
    }


CHARGE_WITH_FLICKER = [
    ("2026-12-17T07:40:00.000Z", False, False, 51),
    ("2026-12-17T08:05:10.000Z", True, False, 50),
    ("2026-12-17T08:05:20.000Z", False, False, 50),
    ("2026-12-17T08:05:21.000Z", True, False, 50),
    ("2026-12-17T08:06:30.000Z", True, True, 51),
    ("2026-12-17T08:07:30.000Z", True, True, 53),
    ("2026-12-17T08:12:00.000Z", True, True, 60),
    ("2026-12-17T08:20:00.000Z", True, True, 70),
    ("2026-12-17T08:20:10.000Z", False, False, 70),
    ("2026-12-17T08:20:11.000Z", True, False, 70),
    ("2026-12-17T08:20:14.000Z", False, False, 70),
]
NOW = _at("2026-12-17T12:30:00+00:00")


def test_heart_rate_hourly_mean_min_max_for_finished_hours_from_coverage():
    data = {
        "heartrate": {
            "coverage_start": _at("2026-12-16T00:00:00+00:00"),
            "data": [
                {"timestamp": "2026-12-15T23:55:00.000Z", "bpm": 99},
                {"timestamp": "2026-12-16T06:01:00.000Z", "bpm": 60},
                {"timestamp": "2026-12-16T06:31:00.000Z", "bpm": 70},
                {"timestamp": "2026-12-16T06:59:59.000Z", "bpm": 56},
                {"timestamp": "2026-12-16T07:10:00.000Z", "bpm": 80},
                {"timestamp": "2026-12-16T09:10:00.000Z", "bpm": 90},
            ],
        }
    }

    heart_rate = _series(build_history(data, now=_at("2026-12-16T09:30:00+00:00")), "heart_rate")

    assert heart_rate.hours == {
        _at("2026-12-16T06:00:00+00:00"): (pytest.approx(62), 56, 70),
        _at("2026-12-16T07:00:00+00:00"): (80, 80, 80),
    }


def test_sleep_hrv_skips_nulls_and_stages_count_from_coverage_with_zero_hours():
    sleep = {
        "id": "s1",
        "type": "long_sleep",
        "day": "2026-12-17",
        "bedtime_start": "2026-12-16T23:45:00.000+01:00",
        "bedtime_end": "2026-12-17T00:25:00.000+01:00",
        "hrv": {"interval": 300.0, "timestamp": "2026-12-16T23:45:00.000+01:00",
                "items": [None, 40.0, 50.0, None, 20.0, 30.0, 10.0, None]},
        "sleep_phase_5_min": "44411342",
    }
    data = {"sleep_detail": {"coverage_start": _at("2026-12-17T00:00:00+01:00"), "data": [sleep]}}

    history = build_history(data, now=_at("2026-12-17T01:00:00+00:00"))

    assert _series(history, "sleep_hrv").hours == {
        _at("2026-12-16T23:00:00+00:00"): (pytest.approx(20), 10, 30),
    }
    assert _series(history, "deep_sleep").hours == {
        _at("2026-12-16T23:00:00+00:00"): 10,
        _at("2026-12-17T00:00:00+00:00"): 0,
    }
    assert _series(history, "rem_sleep").hours[_at("2026-12-16T23:00:00+00:00")] == 5
    assert _series(history, "awake").hours[_at("2026-12-16T23:00:00+00:00")] == 5
    assert _series(history, "light_sleep").hours[_at("2026-12-16T23:00:00+00:00")] == 5


def test_rejected_sleep_adds_no_stage_minutes_or_hrv():
    """The user marked the "rest" record as not sleep; the night beside it still counts."""
    rejected = {
        "id": "r1", "type": "rest", "day": "2026-12-17",
        "bedtime_start": "2026-12-17T14:00:00+00:00", "bedtime_end": "2026-12-17T15:00:00+00:00",
        "hrv": {"interval": 300.0, "timestamp": "2026-12-17T14:00:00+00:00", "items": [40.0] * 12},
        "sleep_phase_5_min": "1" * 12,
    }
    night = {
        "id": "s1", "type": "long_sleep", "day": "2026-12-17",
        "bedtime_start": "2026-12-17T02:00:00+00:00", "bedtime_end": "2026-12-17T03:00:00+00:00",
        "hrv": {"interval": 300.0, "timestamp": "2026-12-17T02:00:00+00:00", "items": [50.0] * 12},
        "sleep_phase_5_min": "1" * 12,
    }
    data = {"sleep_detail": {"coverage_start": _at("2026-12-17T00:00:00+00:00"), "data": [rejected, night]}}

    history = build_history(data, now=_at("2026-12-17T16:00:00+00:00"))

    deep = _series(history, "deep_sleep").hours
    assert deep[_at("2026-12-17T14:00:00+00:00")] == 0
    assert deep[_at("2026-12-17T02:00:00+00:00")] == 60
    assert _series(history, "sleep_hrv").hours == {_at("2026-12-17T02:00:00+00:00"): (50.0, 50.0, 50.0)}


def test_met_counts_only_synced_minutes():
    """Oura pads met to 1440 items; only minutes inside the class_5_min slots are synced."""
    record = {
        "day": "2026-12-17",
        "timestamp": "2026-12-17T04:00:00.000+01:00",
        "met": {"interval": 60.0, "timestamp": "2026-12-17T04:00:00.000+01:00",
                "items": [2.0] * 60 + [4.0] * 30 + [0.9] * 1350},
        "class_5_min": "1" * 18,
    }
    data = {"activity": {"coverage_start": _at("2026-12-17T04:00:00+01:00"), "data": [record]}}

    met = _series(build_history(data, now=NOW), "met")

    assert met.hours == {
        _at("2026-12-17T03:00:00+00:00"): (2.0, 2.0, 2.0),
        _at("2026-12-17T04:00:00+00:00"): (4.0, 4.0, 4.0),
    }


def test_charging_minutes_span_the_charging_flicker_to_the_charger_exit():
    history = build_history(_battery(*CHARGE_WITH_FLICKER), now=NOW)

    charging = _series(history, "charging").hours
    assert charging[_at("2026-12-17T08:00:00+00:00")] == pytest.approx(15)
    assert charging[_at("2026-12-17T09:00:00+00:00")] == 0
    battery = _series(history, "ring_battery").hours
    assert battery[_at("2026-12-17T08:00:00+00:00")][1:] == (50, 70)


def test_charger_gaps_under_two_minutes_join_and_longer_gaps_split():
    history = build_history(
        _battery(
            ("2026-12-17T08:00:00Z", False, False, 40),
            ("2026-12-17T08:10:00Z", True, True, 41),
            ("2026-12-17T08:20:00Z", False, False, 50),
            ("2026-12-17T08:21:00Z", True, True, 51),
            ("2026-12-17T08:30:00Z", False, False, 60),
            ("2026-12-17T08:40:00Z", True, True, 61),
            ("2026-12-17T08:50:00Z", False, False, 70),
        ),
        now=NOW,
    )

    assert _series(history, "charging").hours[_at("2026-12-17T08:00:00+00:00")] == 30


def test_charger_flicker_inside_a_charge_keeps_one_charge():
    """For 0.2 s the ring reported neither charging nor in the charger, then charging alone."""
    history = build_history(
        _battery(
            ("2026-12-20T10:32:51.000Z", True, True, 40),
            ("2026-12-20T10:44:52.400Z", True, True, 80),
            ("2026-12-20T10:45:59.100Z", False, False, 85),
            ("2026-12-20T10:45:59.300Z", True, False, 85),
            ("2026-12-20T10:49:22.300Z", True, True, 87),
            ("2026-12-20T10:53:39.700Z", False, False, 90),
            coverage="2026-12-20T00:00:00+00:00",
        ),
        now=_at("2026-12-20T12:00:00+00:00"),
    )

    charge = _at("2026-12-20T10:53:39.700+00:00") - _at("2026-12-20T10:32:51+00:00")
    charging = _series(history, "charging").hours[_at("2026-12-20T10:00:00+00:00")]
    assert charging == pytest.approx(charge.total_seconds() / 60, abs=1e-6)


FAILED_03_TO_06 = [(_at("2026-12-17T03:00:00+00:00"), _at("2026-12-17T06:00:00+00:00"))]


def _charging_by_hour(history, first: int, last: int) -> list[float | None]:
    hours = _series(history, "charging").hours
    return [hours[_at(f"2026-12-17T{hour:02}:00:00+00:00")] for hour in range(first, last + 1)]


def test_a_failed_window_loses_only_its_own_charging():
    data = _battery(
        ("2026-12-17T02:00:00Z", True, True, 20),
        ("2026-12-17T02:30:00Z", False, False, 60),
        ("2026-12-17T07:50:00Z", False, False, 31),
        ("2026-12-17T08:00:00Z", True, True, 30),
        ("2026-12-17T08:30:00Z", False, False, 70),
        coverage="2026-12-17T00:00:00+00:00",
    )
    data["ring_battery_level"]["failed_windows"] = FAILED_03_TO_06

    history = build_history(data, now=NOW)

    assert _charging_by_hour(history, 1, 8) == [0, 30, None, None, None, 0, 0, 30]
    assert [(e.start, e.end) for e in _events(history, "charging")] == [
        (_at("2026-12-17T02:00:00+00:00"), _at("2026-12-17T02:30:00+00:00")),
        (_at("2026-12-17T08:00:00+00:00"), _at("2026-12-17T08:30:00+00:00")),
    ]
    assert history.event_coverage["charging"] == _at("2026-12-17T06:00:00+00:00")


def test_charges_at_the_edges_of_a_failed_window_count_minutes_but_give_no_event():
    """Their start or end is inside the window, so it is not known."""
    data = _battery(
        ("2026-12-17T02:20:00Z", True, True, 20),
        ("2026-12-17T02:50:00Z", True, True, 60),
        ("2026-12-17T06:10:00Z", True, True, 30),
        ("2026-12-17T06:30:00Z", False, False, 70),
        coverage="2026-12-17T00:00:00+00:00",
    )
    data["ring_battery_level"]["failed_windows"] = FAILED_03_TO_06

    history = build_history(data, now=NOW)

    assert _charging_by_hour(history, 2, 6) == [30, None, None, None, 20]
    assert _events(history, "charging") == []


def test_lone_charging_sample_without_charger_counts_no_minutes():
    history = build_history(
        _battery(
            ("2026-12-16T15:20:00Z", False, False, 70),
            ("2026-12-16T15:30:00Z", True, False, 70),
            ("2026-12-16T15:30:10Z", False, False, 70),
            coverage="2026-12-16T00:00:00+01:00",
        ),
        now=NOW,
    )

    assert sum(_series(history, "charging").hours.values()) == 0


def test_charging_open_at_payload_start_counts_minutes_from_coverage():
    history = build_history(
        _battery(
            ("2026-12-16T23:50:00Z", True, True, 50),
            ("2026-12-17T00:40:00Z", False, False, 90),
            coverage="2026-12-17T00:00:00+00:00",
        ),
        now=NOW,
    )

    assert _series(history, "charging").hours[_at("2026-12-17T00:00:00+00:00")] == 40


def _activity_day(day: str, slots: str) -> dict:
    return {"day": day, "timestamp": f"{day}T04:00:00.000+01:00", "class_5_min": slots,
            "met": {"interval": 60.0, "timestamp": f"{day}T04:00:00.000+01:00", "items": []}}


def test_ring_off_runs_cross_days_and_need_ten_minutes():
    """A lone non-wear slot is under 10 minutes and counts nothing."""
    day1 = "0" * 3 + "1" * 280 + "0" + "1" * 2 + "00"
    day2 = "000" + "1" * 10 + "0" + "1" * 5
    data = {
        "activity": {
            "coverage_start": _at("2026-12-15T04:00:00+01:00"),
            "data": [_activity_day("2026-12-16", day2), _activity_day("2026-12-15", day1)],
        }
    }

    non_wear = _series(build_history(data, now=_at("2026-12-17T00:00:00+00:00")), "non_wear").hours

    assert non_wear[_at("2026-12-15T03:00:00+00:00")] == 15
    assert non_wear[_at("2026-12-16T02:00:00+00:00")] == 10
    assert non_wear[_at("2026-12-16T03:00:00+00:00")] == 15
    assert non_wear[_at("2026-12-15T12:00:00+00:00")] == 0


def test_overlapping_day_records_count_each_minute_once():
    """The user flew from +01:00 to +03:00: the new day's record starts two hours before the last one ends."""
    before = {"day": "2026-12-15", "timestamp": "2026-12-15T04:00:00+01:00", "class_5_min": "0" * 288,
              "met": {"interval": 60.0, "timestamp": "2026-12-15T04:00:00+01:00", "items": [1.0] * 1440}}
    after = {"day": "2026-12-16", "timestamp": "2026-12-16T04:00:00+03:00", "class_5_min": "0" * 24 + "1" * 12,
             "met": {"interval": 60.0, "timestamp": "2026-12-16T04:00:00+03:00", "items": [3.0] * 180}}
    data = {"activity": {"coverage_start": _at("2026-12-15T04:00:00+01:00"), "data": [after, before]}}

    history = build_history(data, now=_at("2026-12-16T05:00:00+00:00"))

    non_wear = _series(history, "non_wear").hours
    assert max(non_wear.values()) == 60
    assert [non_wear[_at(f"2026-12-16T0{h}:00:00+00:00")] for h in (1, 2, 3)] == [60, 60, 0]
    assert _series(history, "met").hours[_at("2026-12-16T01:00:00+00:00")] == (3.0, 3.0, 3.0)


def test_endpoints_without_coverage_produce_nothing():
    data = {
        "heartrate": {"data": [{"timestamp": "2026-12-16T06:01:00Z", "bpm": 60}]},
        "sleep_detail": {},
        "ring_battery_level": {"coverage_start": _at("2026-12-17T00:00:00+01:00"), "data": []},
    }

    history = build_history(data, now=NOW)

    assert history.means == []
    assert [s.series for s in history.sums] == ["charging"]


# A user in New York with Home Assistant in Berlin: Oura's days start six hours
# after Home Assistant's midnight, so the first hours of a covered day belong to
# the Oura day before it.
NEW_YORK = timezone(timedelta(hours=-5))


def _new_york_activity(day: str, slots: str, met: list[float]) -> dict:
    start = datetime.fromisoformat(f"{day}T04:00:00").replace(tzinfo=NEW_YORK).isoformat()
    return {"day": day, "timestamp": start, "class_5_min": slots,
            "met": {"interval": 60.0, "timestamp": start, "items": met}}


def _berlin_client(records: list[dict]) -> OuraApiClient:
    hass = MagicMock()
    hass.config.time_zone = "Europe/Berlin"
    client = OuraApiClient(hass, MagicMock(), MagicMock())
    client._async_get = AsyncMock(return_value={"data": records})
    return client


@pytest.mark.anyio
async def test_hours_before_the_users_day_starts_come_from_the_lead_day():
    # 16 Dec New York runs 09:00Z to 09:00Z next day; Berlin coverage of 17 Dec starts at 23:00Z.
    # It was not worn from 23:00Z to 01:00Z and its MET is 3.0 after 23:00Z.
    lead = _new_york_activity("2026-12-16", "1" * 168 + "0" * 24 + "1" * 96, [1.0] * 840 + [3.0] * 600)
    today = _new_york_activity("2026-12-17", "1" * 12, [2.0] * 60)
    client = _berlin_client([lead, today])

    activity = await client._async_get_activity(date(2026, 12, 17), date(2026, 12, 18))
    history = build_history({"activity": activity}, now=_at("2026-12-17T10:00:00+00:00"))

    assert client._async_get.call_args.args[1] == {"start_date": "2026-12-16", "end_date": "2026-12-18"}
    assert activity["data"] == [today]
    assert activity["coverage_start"] == _at("2026-12-17T00:00:00+01:00")
    non_wear = _series(history, "non_wear").hours
    assert [non_wear[_at(f"2026-12-{h}:00:00+00:00")] for h in ("16T23", "17T00", "17T01")] == [60, 60, 0]
    met = _series(history, "met").hours
    assert met[_at("2026-12-16T23:00:00+00:00")] == (3.0, 3.0, 3.0)
    assert met[_at("2026-12-17T08:00:00+00:00")] == (3.0, 3.0, 3.0)
    assert met[_at("2026-12-17T09:00:00+00:00")] == (2.0, 2.0, 2.0)


@pytest.mark.anyio
async def test_sleep_of_the_lead_day_after_coverage_counts_and_stays_out_of_the_sensor_data():
    nap_start = datetime(2026, 12, 16, 19, tzinfo=NEW_YORK).isoformat()  # 00:00Z on 17 Dec
    nap = {"id": "n1", "type": "late_nap", "day": "2026-12-16",
           "bedtime_start": nap_start, "bedtime_end": "2026-12-17T01:00:00+00:00",
           "sleep_phase_5_min": "1" * 12}
    night = {"id": "s1", "type": "long_sleep", "day": "2026-12-17",
             "bedtime_start": "2026-12-17T03:00:00+00:00", "bedtime_end": "2026-12-17T04:00:00+00:00",
             "sleep_phase_5_min": "2" * 12}
    client = _berlin_client([nap, night])

    sleep = await client._async_get_sleep_detail(date(2026, 12, 17), date(2026, 12, 18))
    history = build_history({"sleep_detail": sleep}, now=_at("2026-12-17T05:00:00+00:00"))

    assert sleep["data"] == [night]
    assert sleep["lead"] == [nap]
    assert _series(history, "deep_sleep").hours[_at("2026-12-17T00:00:00+00:00")] == 60
    assert _series(history, "light_sleep").hours[_at("2026-12-17T03:00:00+00:00")] == 60


def test_sleep_event_carries_exact_times():
    sleep = {
        "id": "sleep-1",
        "type": "long_sleep",
        "day": "2026-12-17",
        "bedtime_start": "2026-12-16T22:00:00.000+01:00",
        "bedtime_end": "2026-12-17T06:30:00.000+01:00",
        "sleep_phase_5_min": "4421",
        "total_sleep_duration": 27000,
        "deep_sleep_duration": 3000,
        "efficiency": 88,
    }
    data = {"sleep_detail": {"coverage_start": _at("2026-12-17T00:00:00+01:00"), "data": [sleep]}}

    [event] = _events(build_history(data, now=NOW), "sleep")

    assert (event.uid, event.start, event.end) == (
        "sleep-1",
        _at("2026-12-16T22:00:00+01:00"),
        _at("2026-12-17T06:30:00+01:00"),
    )
    assert event.summary == "Sleep"
    assert "Deep 50 min" in event.description


def test_rejected_sleep_is_no_event():
    rejected = {"id": "r1", "type": "rest", "day": "2026-12-17",
                "bedtime_start": "2026-12-17T14:00:00+00:00", "bedtime_end": "2026-12-17T15:00:00+00:00",
                "sleep_phase_5_min": "1" * 12}
    data = {"sleep_detail": {"coverage_start": _at("2026-12-17T00:00:00+00:00"), "data": [rejected]}}

    assert _events(build_history(data, now=NOW), "sleep") == []


def test_charging_session_event_spans_the_charging_flicker_to_the_charger_exit():
    [event] = _events(build_history(_battery(*CHARGE_WITH_FLICKER), now=NOW), "charging")

    assert (event.start, event.end) == (
        _at("2026-12-17T08:05:10+00:00"),
        _at("2026-12-17T08:20:10+00:00"),
    )
    assert event.description == "Battery 50 % to 70 %"


def test_charger_gaps_under_two_minutes_join_events_and_longer_gaps_split_them():
    history = build_history(
        _battery(
            ("2026-12-17T08:00:00Z", False, False, 40),
            ("2026-12-17T08:10:00Z", True, True, 41),
            ("2026-12-17T08:20:00Z", False, False, 50),
            ("2026-12-17T08:21:00Z", True, True, 51),
            ("2026-12-17T08:30:00Z", False, False, 60),
            ("2026-12-17T08:40:00Z", True, True, 61),
            ("2026-12-17T08:50:00Z", False, False, 70),
        ),
        now=NOW,
    )

    assert [(e.start, e.end) for e in _events(history, "charging")] == [
        (_at("2026-12-17T08:10:00+00:00"), _at("2026-12-17T08:30:00+00:00")),
        (_at("2026-12-17T08:40:00+00:00"), _at("2026-12-17T08:50:00+00:00")),
    ]


def test_lone_charging_sample_without_charger_is_no_event():
    history = build_history(
        _battery(
            ("2026-12-16T15:20:00Z", False, False, 70),
            ("2026-12-16T15:30:00Z", True, False, 70),
            ("2026-12-16T15:30:10Z", False, False, 70),
            coverage="2026-12-16T00:00:00+01:00",
        ),
        now=NOW,
    )

    assert _events(history, "charging") == []


def test_charge_that_began_in_the_lead_before_coverage_is_no_event():
    history = build_history(
        _battery(
            ("2026-12-16T23:50:00Z", True, True, 50),
            ("2026-12-17T00:40:00Z", False, False, 90),
            coverage="2026-12-17T00:00:00+00:00",
        ),
        now=NOW,
    )

    assert _events(history, "charging") == []


def test_charge_after_coverage_without_lead_samples_is_an_event():
    """A flat ring sends no samples until it is in the charger: its first sample is the real start."""
    history = build_history(
        _battery(
            ("2026-12-17T07:00:00Z", True, True, 0),
            ("2026-12-17T08:00:00Z", False, False, 60),
            coverage="2026-12-17T00:00:00+00:00",
        ),
        now=NOW,
    )

    [event] = _events(history, "charging")
    assert (event.start, event.end) == (_at("2026-12-17T07:00:00+00:00"), _at("2026-12-17T08:00:00+00:00"))


def test_still_in_charger_ends_at_last_sample():
    history = build_history(
        _battery(
            ("2026-12-17T10:00:00Z", False, False, 30),
            ("2026-12-17T10:20:00Z", True, True, 31),
            ("2026-12-17T10:50:00Z", True, True, 60),
        ),
        now=NOW,
    )

    [event] = _events(history, "charging")
    assert event.end == _at("2026-12-17T10:50:00+00:00")


def test_ring_off_events_need_ten_minutes_and_a_known_start():
    """A run open at the first slot has no known start; a lone slot is under 10 minutes."""
    day1 = "0" * 3 + "1" * 280 + "0" + "1" * 2 + "00"
    day2 = "000" + "1" * 10 + "0" + "1" * 5
    data = {
        "activity": {
            "coverage_start": _at("2026-12-15T04:00:00+01:00"),
            "data": [_activity_day("2026-12-16", day2), _activity_day("2026-12-15", day1)],
        }
    }

    [event] = _events(build_history(data, now=_at("2026-12-17T00:00:00+00:00")), "ring_off")

    assert (event.start, event.end) == (
        _at("2026-12-16T02:50:00+00:00"),
        _at("2026-12-16T03:15:00+00:00"),
    )


def test_records_become_events():
    coverage = _at("2026-12-17T00:00:00+01:00")
    data = {
        "workout": {"coverage_start": coverage, "data": [{
            "id": "w1", "activity": "walking", "calories": 120.4, "distance": 2500.0,
            "intensity": "moderate", "day": "2026-12-17",
            "start_datetime": "2026-12-17T17:00:00.000+01:00",
            "end_datetime": "2026-12-17T17:30:00.000+01:00"}]},
        "session": {"coverage_start": coverage, "data": [{
            "id": "m1", "type": "meditation", "day": "2026-12-17",
            "start_datetime": "2026-12-17T08:00:00+01:00",
            "end_datetime": "2026-12-17T08:10:00+01:00"}]},
        "rest_mode": {"coverage_start": coverage, "data": [{
            "id": "r1", "start_day": "2026-12-17",
            "start_time": "2026-12-17T01:00:00+01:00", "end_time": None}]},
        "enhanced_tag": {"coverage_start": coverage, "data": [{
            "id": "t1", "tag_type_code": "tag_generic_caffeine", "custom_name": None,
            "comment": "espresso", "start_day": "2026-12-17",
            "start_time": "2026-12-17T09:00:00+01:00", "end_time": None}]},
    }

    history = build_history(data, now=NOW)

    by_kind = {e.kind: e for e in history.events}
    assert (by_kind["workout"].summary, by_kind["workout"].start, by_kind["workout"].end) == (
        "Walking", _at("2026-12-17T17:00:00+01:00"), _at("2026-12-17T17:30:00+01:00"))
    assert "120 kcal" in by_kind["workout"].description
    assert by_kind["session"].summary == "Meditation"
    assert by_kind["rest_mode"].ongoing
    assert by_kind["tag"].summary == "Caffeine"
    assert by_kind["tag"].description == "espresso"
    assert by_kind["tag"].end - by_kind["tag"].start == timedelta(minutes=1)
    assert not by_kind["tag"].ongoing
    assert history.event_coverage == {
        "workout": coverage, "session": coverage, "rest_mode": coverage, "tag": coverage,
    }


def _new_york_workout(uid: str, day: str, start: datetime) -> dict:
    return {"id": uid, "activity": "walking", "intensity": "easy", "day": day,
            "start_datetime": start.isoformat(),
            "end_datetime": (start + timedelta(minutes=30)).isoformat()}


@pytest.mark.anyio
async def test_lead_day_workouts_keep_the_first_hours_of_the_window_in_the_calendar():
    """The Berlin window starts at 23:00Z; New York's day before runs until 05:00Z."""
    late = _new_york_workout("late", "2026-12-16", datetime(2026, 12, 16, 20, tzinfo=NEW_YORK))  # 01:00Z
    early = _new_york_workout("early", "2026-12-16", datetime(2026, 12, 16, 9, tzinfo=NEW_YORK))  # 14:00Z
    client = _berlin_client([early, late])

    workout = await client._async_get_workout(date(2026, 12, 17), date(2026, 12, 18))
    history = build_history({"workout": workout}, now=_at("2026-12-17T10:00:00+00:00"))

    assert workout["data"] == []
    assert [e.uid for e in _events(history, "workout")] == ["early", "late"]
    assert history.event_coverage["workout"] == _at("2026-12-16T23:00:00+00:00")
