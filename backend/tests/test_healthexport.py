"""BUILD_SPEC §5.1, §5.3 -- payload parsing, units and local dates."""

from __future__ import annotations

from datetime import date

import pytest

from app.services.healthexport import (
    PayloadError,
    parse_local_date,
    parse_payload,
)

TODAY = date(2026, 9, 20)


def parse(payload, **kw):
    return parse_payload(payload, today=TODAY, **kw)


# --- shapes ---------------------------------------------------------------


def test_a_single_day_object():
    result = parse({"date": "2026-09-14", "weight": 93.8, "energy": 2130})
    assert result.ok
    assert result.days[0].date == date(2026, 9, 14)
    assert result.days[0].weight_kg == 93.8
    assert result.days[0].calories == 2130


def test_a_bare_array_and_a_days_wrapper_are_equivalent():
    entries = [
        {"date": "2026-09-14", "weight": 93.8},
        {"date": "2026-09-15", "weight": 93.6},
    ]
    assert len(parse(entries).days) == 2
    assert len(parse({"days": entries}).days) == 2


def test_obvious_aliases_are_accepted():
    """A Shortcut's JSON is assembled by hand on a phone; `weight_kg` and
    `calories` are the names someone would naturally type."""
    result = parse({"date": "2026-09-14", "weight_kg": 93.8, "calories": 2130})
    assert result.days[0].weight_kg == 93.8
    assert result.days[0].calories == 2130


def test_numbers_sent_as_strings_are_accepted():
    result = parse({"date": "2026-09-14", "weight": "93.8", "energy": "2130"})
    assert result.days[0].weight_kg == 93.8


def test_a_non_object_body_is_a_whole_payload_error():
    with pytest.raises(PayloadError):
        parse("just a string")


# --- §5.1 local dates -----------------------------------------------------


def test_a_late_evening_entry_stays_on_its_local_date():
    """ACCEPTANCE: a 23:30 +0200 entry lands on that local date, not the next
    UTC one. Convert first and the calories land on the wrong day, one weekly
    bucket is short-changed and its neighbour gets a bonus."""
    result = parse({"date": "2026-09-14 23:30:00 +0200", "energy": 2130})
    assert result.days[0].date == date(2026, 9, 14)


def test_an_after_midnight_weigh_in_belongs_to_the_previous_day():
    """A 01:00 reading is the end of the night before, not the start of the
    morning."""
    result = parse({"date": "2026-09-15 01:00:00 +0200", "weight": 93.8})
    assert result.days[0].date == date(2026, 9, 14)


def test_the_rollover_hour_is_the_boundary():
    before = parse({"date": "2026-09-15 03:59:00 +0200", "weight": 93.8})
    after = parse({"date": "2026-09-15 04:00:00 +0200", "weight": 93.8})
    assert before.days[0].date == date(2026, 9, 14)
    assert after.days[0].date == date(2026, 9, 15)


def test_a_plain_calendar_date_never_rolls_over():
    """No time component means no ambiguity to resolve."""
    assert parse({"date": "2026-09-15", "weight": 93.8}).days[0].date == date(2026, 9, 15)


def test_offset_formats_are_tolerated():
    for text in (
        "2026-09-14T23:30:00+02:00",
        "2026-09-14 23:30:00 +0200",
        "2026-09-14T23:30:00Z",
    ):
        assert parse_local_date(text) == date(2026, 9, 14)


def test_an_unparseable_date_is_reported_not_guessed():
    result = parse({"date": "last tuesday", "weight": 93.8})
    assert result.days == []
    assert "not a recognisable date" in result.errors[0]


# --- §5.3 units -----------------------------------------------------------


def test_kilojoules_are_converted():
    """ACCEPTANCE: a kJ-flagged payload converts. 8912 kJ is 2130 kcal; read as
    kcal it is a 4.184x error that yields a TDEE near 8000 and a goal line that
    looks fine because nothing checks it."""
    result = parse({"date": "2026-09-14", "energy": 8912, "energy_unit": "kJ"})
    assert abs(result.days[0].calories - 2130) < 1.0


def test_energy_units_are_case_insensitive():
    for unit in ("kJ", "kj", "KJ"):
        result = parse({"date": "2026-09-14", "energy": 8912, "energy_unit": unit})
        assert abs(result.days[0].calories - 2130) < 1.0


def test_pounds_are_converted():
    result = parse({"date": "2026-09-14", "weight": 206.8, "weight_unit": "lb"})
    assert abs(result.days[0].weight_kg - 93.8) < 0.1


def test_an_unknown_unit_is_rejected_and_logged():
    """ACCEPTANCE: never a silent pass-through with an assumed unit."""
    result = parse({"date": "2026-09-14", "energy": 8912, "energy_unit": "joules"})
    assert result.days == []
    assert "unknown unit" in result.errors[0]

    mass = parse({"date": "2026-09-14", "weight": 93.8, "weight_unit": "stone"})
    assert mass.days == []
    assert "unknown unit" in mass.errors[0]


def test_energy_defaults_to_kcal_when_unstated():
    assert parse({"date": "2026-09-14", "energy": 2130}).days[0].calories == 2130


# --- §5.3 bounds ----------------------------------------------------------


def test_implausible_weights_are_rejected():
    for weight in (12.0, 450.0):
        result = parse({"date": "2026-09-14", "weight": weight})
        assert result.days == []
        assert "out of range" in result.errors[0]


def test_an_energy_total_above_the_ceiling_is_rejected():
    result = parse({"date": "2026-09-14", "energy": 25000})
    assert result.days == []
    assert "above the ceiling" in result.errors[0]


def test_an_energy_total_below_the_floor_is_absence_not_a_fault():
    """One snack logged, or none yet, is incomplete logging rather than a bad
    reading. Flagging it would mark nearly every push as failed once a whole
    week is in scope, drowning the signal that ingestion has actually broken."""
    result = parse({"date": "2026-09-14", "weight": 93.8, "energy": 150})
    assert result.ok
    assert result.days[0].weight_kg == 93.8
    assert result.days[0].calories is None


def test_dates_far_outside_the_plausible_window_are_rejected():
    assert parse({"date": "2019-01-01", "weight": 93.8}).days == []
    assert parse({"date": "2027-01-01", "weight": 93.8}).days == []


def test_tomorrow_is_allowed():
    """A phone an hour ahead of the server is not an error."""
    assert parse({"date": "2026-09-21", "weight": 93.8}).days != []


def test_a_day_with_neither_value_is_rejected():
    result = parse({"date": "2026-09-14"})
    assert result.days == []
    assert "no weight and no energy" in result.errors[0]


# --- partial failure ------------------------------------------------------


def test_one_bad_day_never_costs_the_payload_its_good_days():
    """That is how a week silently drops out of the TDEE average."""
    result = parse(
        [
            {"date": "2026-09-14", "weight": 93.8},
            {"date": "nonsense", "weight": 93.7},
            {"date": "2026-09-16", "weight": 93.5},
        ]
    )
    assert [d.date for d in result.days] == [date(2026, 9, 14), date(2026, 9, 16)]
    assert len(result.errors) == 1
    assert not result.ok


def test_a_repeated_date_collapses_to_one_day():
    """So the upsert never fights itself inside a single request."""
    result = parse(
        [
            {"date": "2026-09-14", "weight": 93.8},
            {"date": "2026-09-14", "energy": 2130},
        ]
    )
    assert len(result.days) == 1
    assert result.days[0].weight_kg == 93.8
    assert result.days[0].calories == 2130


def test_a_zero_energy_total_is_absence_not_a_bad_reading():
    """The morning push runs before anything has been eaten. Treating that zero
    as an error would throw the weigh-in away every single day."""
    result = parse({"date": "2026-09-14", "weight": 93.8, "energy": 0})
    assert result.ok
    assert result.days[0].weight_kg == 93.8
    assert result.days[0].calories is None


def test_a_bad_field_costs_only_that_field():
    result = parse({"date": "2026-09-14", "weight": 93.8, "energy": 25000})
    assert result.days[0].weight_kg == 93.8
    assert result.days[0].calories is None
    assert "above the ceiling" in result.errors[0]


def test_a_bad_unit_on_one_field_keeps_the_other():
    result = parse(
        {"date": "2026-09-14", "weight": 93.8, "energy": 8912, "energy_unit": "joules"}
    )
    assert result.days[0].weight_kg == 93.8
    assert result.days[0].calories is None
    assert "unknown unit" in result.errors[0]


def test_a_day_whose_every_field_failed_is_dropped_with_the_reason():
    result = parse({"date": "2026-09-14", "weight": 450.0})
    assert result.days == []
    assert "out of range" in result.errors[0]


# --- raw sample arrays (the week-window Shortcut) -------------------------


def samples(**kw):
    body = {
        "weight_values": [],
        "weight_dates": [],
        "energy_values": [],
        "energy_dates": [],
    }
    body.update(kw)
    return body


def test_samples_are_bucketed_into_local_days():
    result = parse(
        samples(
            weight_values=[93.8, 93.6],
            weight_dates=["2026-09-14 07:12:00", "2026-09-15 07:04:00"],
            energy_values=[600, 700, 830, 2100],
            energy_dates=[
                "2026-09-14 08:30:00",
                "2026-09-14 13:10:00",
                "2026-09-14 19:40:00",
                "2026-09-15 19:00:00",
            ],
        )
    )
    assert result.ok
    assert [d.date for d in result.days] == [date(2026, 9, 14), date(2026, 9, 15)]
    assert result.days[0].weight_kg == 93.8
    assert result.days[0].calories == 2130
    assert result.days[1].calories == 2100


def test_a_days_meals_are_summed_and_never_bounds_checked_individually():
    """A 400 kcal lunch is not an out-of-range calorie figure."""
    result = parse(
        samples(
            energy_values=[400, 400, 400, 400, 400],
            energy_dates=["2026-09-14 12:00:00"] * 5,
        )
    )
    assert result.ok
    assert result.days[0].calories == 2000


def test_the_earliest_weight_of_the_day_wins():
    """The morning weigh-in is the measurement the whole method is built on."""
    result = parse(
        samples(
            weight_values=[94.6, 93.8],
            weight_dates=["2026-09-14 21:30:00", "2026-09-14 07:12:00"],
        )
    )
    assert result.days[0].weight_kg == 93.8


def test_sample_dates_honour_the_rollover_hour():
    result = parse(
        samples(
            energy_values=[2130],
            energy_dates=["2026-09-15 01:15:00"],
        )
    )
    assert result.days[0].date == date(2026, 9, 14)


def test_sample_units_are_applied_to_every_value():
    result = parse(
        samples(
            energy_values=[4456, 4456],
            energy_dates=["2026-09-14 12:00:00", "2026-09-14 19:00:00"],
            energy_unit="kJ",
        )
    )
    assert abs(result.days[0].calories - 2130) < 1.0


def test_mismatched_sample_arrays_are_a_whole_payload_error():
    with pytest.raises(PayloadError):
        parse(
            samples(
                weight_values=[93.8, 93.6], weight_dates=["2026-09-14 07:00:00"]
            )
        )


def test_a_lone_sample_sent_as_a_bare_value_is_accepted():
    """Shortcuts collapses a one-element list to a scalar."""
    result = parse(
        samples(weight_values=93.8, weight_dates="2026-09-14 07:12:00")
    )
    assert result.days[0].weight_kg == 93.8


def test_empty_sample_arrays_produce_no_days_and_no_errors():
    """A phone with nothing new to say must not look like a failure."""
    result = parse(samples())
    assert result.days == []
    assert result.ok


def test_samples_outside_the_window_are_ignored_quietly():
    result = parse(
        samples(
            weight_values=[93.8, 99.0],
            weight_dates=["2026-09-14 07:00:00", "2019-01-01 07:00:00"],
        )
    )
    assert [d.date for d in result.days] == [date(2026, 9, 14)]
    assert result.ok


def test_a_week_of_samples_yields_a_week_of_days():
    dates, values = [], []
    for offset in range(7):
        day = date(2026, 9, 14 + offset)
        dates.append(f"{day.isoformat()} 07:00:00")
        values.append(93.8 - offset * 0.1)
    result = parse_payload(
        samples(weight_values=values, weight_dates=dates), today=date(2026, 9, 22)
    )
    assert len(result.days) == 7


def test_float32_noise_is_rounded_away():
    """HealthKit hands out float32, so a real 95.8kg scale reading arrives as
    95.80000305175781. Observed from a live device."""
    result = parse(
        {"date": "2026-09-14", "weight": 95.80000305175781, "energy": 456.53999999999996}
    )
    assert result.days[0].weight_kg == 95.8
    assert result.days[0].calories == 456.5


def test_newline_joined_lists_are_split():
    """A JSON body field typed as Text instead of Array does not fail in
    Shortcuts -- it silently joins the list into one newline-separated string.
    Observed from a real device, so it must not cost the payload."""
    result = parse(
        {
            "weight_values": ["95.8\n95.8"],
            "weight_dates": ["2026-09-14 07:52:00\n2026-09-14 07:52:00"],
            "energy_values": ["329\n81.9\n45.64"],
            "energy_dates": [
                "2026-09-14 16:38:00\n2026-09-14 16:38:00\n2026-09-14 20:51:00"
            ],
        }
    )
    assert result.ok
    assert result.days[0].weight_kg == 95.8
    assert result.days[0].calories == 456.5


def test_a_bare_newline_joined_string_is_split_too():
    result = parse(
        {
            "weight_values": "95.8\n95.6",
            "weight_dates": "2026-09-14 07:52:00\n2026-09-15 07:40:00",
        }
    )
    assert [d.date for d in result.days] == [date(2026, 9, 14), date(2026, 9, 15)]


def test_blank_lines_in_a_joined_list_are_ignored():
    result = parse(
        {
            "weight_values": "95.8\n\n95.6\n",
            "weight_dates": "2026-09-14 07:52:00\n\n2026-09-15 07:40:00\n",
        }
    )
    assert len(result.days) == 2


def test_a_kj_value_read_as_kcal_is_flagged_without_being_rejected():
    """The one mistake the accept range cannot catch: 2130 kcal sent as 8912 kJ
    lands at ~8900 if the unit is wrong, which is inside 300-10000 and would
    otherwise inflate TDEE by 4.184x while every screen looked plausible."""
    result = parse({"date": "2026-09-14", "weight": 93.8, "energy": 8912})

    assert result.ok, "still accepted -- it is a warning, not a rejection"
    assert result.days[0].calories == 8912
    assert len(result.warnings) == 1
    assert "energy_unit" in result.warnings[0]


def test_an_ordinary_day_raises_no_warning():
    result = parse({"date": "2026-09-14", "weight": 93.8, "energy": 2130})
    assert result.warnings == []


def test_a_very_light_day_is_flagged_too():
    result = parse({"date": "2026-09-14", "energy": 600})
    assert len(result.warnings) == 1


def test_warnings_are_raised_for_sample_payloads_as_well():
    result = parse(
        samples(energy_values=[4456, 4456], energy_dates=["2026-09-14 12:00:00"] * 2)
    )
    assert result.ok
    assert len(result.warnings) == 1


def test_a_goal_start_widens_the_accepted_backdating_window():
    older = {"date": "2025-06-01", "weight": 93.8}
    assert parse(older).days == []
    assert parse(older, goal_start=date(2026, 1, 1)).days != []


# --- the metric-named shape ----------------------------------------------
#
# One Shortcut body, fixed field names, the metric picked per copy. The older
# `weight_values` / `energy_values` shape needed a new key per metric, which is
# the whole reason this one exists.


def metric(name, values, dates, **kw):
    return {"metric": name, "values": values, "dates": dates, **kw}


def test_a_named_metric_lands_in_daily_metrics():
    result = parse(
        metric(
            "carbohydrates",
            [42, 31.5],
            ["2026-09-14 08:30:00", "2026-09-14 13:10:00"],
            unit="g",
        )
    )
    assert result.ok
    assert result.days == [], "carbohydrates has no daily_logs column"
    assert len(result.metrics) == 1
    assert result.metrics[0].date == date(2026, 9, 14)
    assert result.metrics[0].metric == "carbohydrates"
    assert result.metrics[0].value == 73.5, "summed across the day"
    assert result.metrics[0].unit == "g"


def test_weight_and_energy_route_to_their_columns_not_daily_metrics():
    """The new shape has to replace the old one outright, or the phone keeps
    two different bodies alive for no reason."""
    result = parse(
        metric("weight", [93.8], ["2026-09-14 07:12:00"], unit="kg")
    )
    assert result.metrics == []
    assert result.days[0].weight_kg == 93.8

    result = parse(metric("dietary_energy", [2130], ["2026-09-14 19:00:00"]))
    assert result.metrics == []
    assert result.days[0].calories == 2130


def test_the_health_sample_display_name_is_accepted_verbatim():
    """Shortcuts shows these as 'Dietary Carbohydrates' / 'Body Mass'; typing an
    exact canonical string on a phone keyboard is what fails unattended."""
    assert (
        parse(metric("Dietary Carbohydrates", [42], ["2026-09-14 08:30:00"]))
        .metrics[0]
        .metric
        == "carbohydrates"
    )
    assert parse(metric("Body Mass", [93.8], ["2026-09-14 07:12:00"])).days[
        0
    ].weight_kg == 93.8


def test_an_unknown_metric_is_a_hard_reject():
    """A typo that parsed to nothing would look exactly like a working push with
    an empty week in Health, and the phone would repeat it daily."""
    with pytest.raises(PayloadError, match="not one of"):
        parse(metric("dietary_unobtainium", [1], ["2026-09-14 08:30:00"]))


def test_a_metric_unit_is_converted_never_assumed():
    result = parse(metric("protein", [42000], ["2026-09-14 08:30:00"], unit="mg"))
    assert result.metrics[0].value == 42.0

    with pytest.raises(PayloadError, match="unknown unit"):
        parse(metric("protein", [42], ["2026-09-14 08:30:00"], unit="scoops"))


def test_weight_still_takes_the_earliest_reading_of_the_day():
    result = parse(
        metric(
            "weight",
            [94.4, 93.8],
            ["2026-09-14 19:40:00", "2026-09-14 07:12:00"],
        )
    )
    assert result.days[0].weight_kg == 93.8


def test_several_metrics_in_one_body_collapse_to_one_day():
    result = parse(
        {
            "metrics": [
                metric("weight", [93.8], ["2026-09-14 07:12:00"]),
                metric("dietary_energy", [2130], ["2026-09-14 19:00:00"]),
                metric("carbohydrates", [210], ["2026-09-14 19:00:00"]),
            ]
        }
    )
    assert result.ok
    assert len(result.days) == 1, "one row per date, or the upserts fight"
    assert result.days[0].weight_kg == 93.8
    assert result.days[0].calories == 2130
    assert [v.metric for v in result.metrics] == ["carbohydrates"]


def test_newline_joined_lists_survive_the_metric_shape_too():
    """A Shortcuts JSON field typed as Text joins a list with newlines."""
    result = parse(
        metric(
            "carbohydrates",
            "42\n31.5",
            "2026-09-14 08:30:00\n2026-09-14 13:10:00",
        )
    )
    assert result.metrics[0].value == 73.5


def test_a_metric_carries_no_plausibility_bounds_yet():
    """Nothing derives from these, so there is no range to defend -- but a
    negative gram count is arithmetic gone wrong, not a big day."""
    assert parse(metric("carbohydrates", [900], ["2026-09-14 08:30:00"])).ok

    result = parse(metric("carbohydrates", [-5], ["2026-09-14 08:30:00"]))
    assert result.metrics == []
    assert "negative" in result.errors[0]


def test_metric_samples_outside_the_window_are_dropped_not_fatal():
    result = parse(
        metric(
            "steps",
            [8000, 9000],
            ["2020-01-01 12:00:00", "2026-09-14 12:00:00"],
        )
    )
    assert result.ok
    assert [v.date for v in result.metrics] == [date(2026, 9, 14)]


# --- fields a phone may send once per sample ------------------------------


def test_a_repeated_unit_collapses_to_one():
    """Shortcuts reads unit per sample, so binding it inside the loop sends one
    copy per reading. They all agree; that is not a problem worth an error."""
    result = parse(
        metric(
            "carbohydrates",
            [42, 31.5],
            ["2026-09-14 08:30:00", "2026-09-14 13:10:00"],
            unit="g\ng",
        )
    )
    assert result.ok
    assert result.metrics[0].value == 73.5


def test_a_repeated_metric_name_collapses_too():
    result = parse(
        metric(
            "Dietary Carbohydrates\nDietary Carbohydrates",
            [42],
            ["2026-09-14 08:30:00"],
        )
    )
    assert result.metrics[0].metric == "carbohydrates"


def test_the_magnitude_bound_by_mistake_names_the_mistake():
    """The field next to 'Type' in Get Details is the sample's magnitude --
    '57,4 g' -- and binding it is the easy slip. The message has to be readable
    on a phone, because that is where it will be read."""
    with pytest.raises(PayloadError) as exc:
        parse(
            metric(
                "57,4 g\n0 g\n1,072 g",
                [57.4, 0, 1.0724],
                ["2026-09-08 16:38:06", "2026-09-08 16:38:13", "2026-09-08 16:38:19"],
            )
        )
    assert "per-sample detail" in str(exc.value)
    assert "plain text value" in str(exc.value)


def test_disagreeing_units_are_never_silently_collapsed():
    """Collapsing a uniform list must not become 'take the first one'."""
    with pytest.raises(PayloadError, match="whole request"):
        parse(metric("protein", [42, 42000], ["2026-09-14 08:30:00"] * 2, unit="g\nmg"))


def test_a_missing_metric_inside_a_metrics_list_is_named():
    with pytest.raises(PayloadError, match="metric: missing"):
        parse({"metrics": [{"values": [42], "dates": ["2026-09-14 08:30:00"]}]})


def test_an_empty_metric_is_named_not_dropped_to_the_per_day_shape():
    """A field cleared on the phone and not yet retyped sends "". Treated as
    absent, the body falls through to the per-day shape and is rejected for a
    missing `date` -- a field it never had, at HTTP 200. Observed in the wild
    between two edits of the shortcut."""
    with pytest.raises(PayloadError, match="metric: missing"):
        parse(
            {
                "metric": "",
                "values": [42],
                "dates": ["2026-09-14 08:30:00"],
                "unit": "g",
            }
        )


# --- duration metrics (sleep) ---------------------------------------------


def sleep(values, dates, end_dates=None, **kw):
    body = {"metric": "Sleep", "values": values, "dates": dates, **kw}
    if end_dates is not None:
        body["end_dates"] = end_dates
    return body


def test_sleep_spans_from_falling_asleep_to_waking():
    """Not the sum of the segments. The two differ by the brief wakes between
    them, and the span is what a person means by how long they slept."""
    result = parse(
        sleep(
            ["Asleep", "Asleep"],
            ["2026-09-14 23:30:00", "2026-09-15 02:00:00"],
            ["2026-09-15 01:00:00", "2026-09-15 05:15:00"],
        )
    )
    assert result.ok
    assert len(result.metrics) == 1
    assert result.metrics[0].value == 345, "23:30 -> 05:15, gap included"
    assert result.metrics[0].unit == "min"


def test_a_night_is_labelled_by_the_evening_it_started():
    """The whole reason sleep has its own boundary. At the 04:00 rollover the
    02:00 segment falls back a day while the 05:15 one does not, and one night
    is reported as two short ones."""
    result = parse(
        sleep(
            ["Asleep", "Asleep", "Asleep"],
            [
                "2026-09-14 23:30:00",
                "2026-09-15 02:00:00",
                "2026-09-15 05:15:00",
            ],
            [
                "2026-09-15 01:00:00",
                "2026-09-15 05:00:00",
                "2026-09-15 07:00:00",
            ],
        )
    )
    assert [v.date for v in result.metrics] == [date(2026, 9, 14)]


def test_in_bed_is_skipped_not_counted():
    """Health interleaves it with the asleep states; counting it would report
    time spent reading in bed as sleep."""
    result = parse(
        sleep(
            ["In Bed", "Asleep"],
            ["2026-09-14 23:00:00", "2026-09-14 23:30:00"],
            ["2026-09-15 07:00:00", "2026-09-15 05:00:00"],
        )
    )
    assert result.metrics[0].value == 330, "23:30 -> 05:00, not In Bed's 07:00"


def test_the_finer_sleep_stages_all_count():
    result = parse(
        sleep(
            ["Asleep Core", "Asleep REM", "Asleep Deep"],
            ["2026-09-14 23:00:00"] * 3,
            ["2026-09-14 23:30:00"] * 3,
        )
    )
    assert result.metrics[0].value == 30


def test_sleep_without_end_dates_is_refused_with_the_reason():
    """What the phone actually sent. Storing the states, or the starts alone,
    would be storing something that is not sleep duration."""
    with pytest.raises(PayloadError, match="needs end_dates"):
        parse(
            sleep(
                ["Asleep", "In Bed"],
                ["2026-08-28 02:00:00", "2026-08-28 02:00:00"],
            )
        )


def test_misaligned_sleep_lists_are_refused():
    with pytest.raises(PayloadError, match="must line up"):
        parse(
            sleep(
                ["Asleep", "Asleep"],
                ["2026-09-14 23:30:00"],
                ["2026-09-15 05:00:00"],
            )
        )


def test_an_impossible_segment_is_reported_not_stored():
    result = parse(
        sleep(
            ["Asleep", "Asleep"],
            ["2026-09-14 23:30:00", "2026-09-15 02:00:00"],
            ["2026-09-14 22:00:00", "2026-09-15 05:00:00"],
        )
    )
    assert result.metrics[0].value == 180, "the good segment still bounds the night"
    assert "ending at or before it starts" in result.errors[0]


def test_dietary_calories_is_the_same_metric_as_dietary_energy():
    """Shortcuts labels the type differently across iOS versions; both pick the
    same HealthKit samples."""
    result = parse(
        metric("Dietary Calories", [329, 81.9], ["2026-09-14 08:30:00"] * 2, unit="kcal")
    )
    assert result.metrics == []
    assert result.days[0].calories == 410.9


def test_the_night_is_bounded_by_its_outermost_segments():
    """This source chops a night into schedule-shaped pieces, so the seams are
    an artefact while the outer edges are real."""
    result = parse(
        sleep(
            ["Asleep", "Asleep", "Asleep"],
            ["2026-09-14 23:45:00", "2026-09-15 01:15:00", "2026-09-15 05:15:00"],
            ["2026-09-15 01:00:00", "2026-09-15 05:00:00", "2026-09-15 07:30:00"],
        )
    )
    assert result.metrics[0].value == 465, "23:45 -> 07:30, seams ignored"


def test_the_start_and_end_date_fields_accept_the_obvious_spellings():
    """A sleep shortcut is the first with two date lists, so naming the first
    one explicitly is what someone would type on a phone."""
    span = parse(
        sleep(["Asleep"], ["2026-09-14 23:30:00"], ["2026-09-15 07:00:00"])
    ).metrics[0].value

    for starts, ends in (
        ("start_dates", "end_dates"),
        ("startdates", "enddates"),
        ("start_times", "end_times"),
    ):
        result = parse(
            {
                "metric": "Sleep",
                "values": ["Asleep"],
                starts: ["2026-09-14 23:30:00"],
                ends: ["2026-09-15 07:00:00"],
            }
        )
        assert result.ok, f"{starts}/{ends} rejected"
        assert result.metrics[0].value == span


def test_a_spurious_morning_segment_is_set_aside_not_spanned():
    """Observed: Sleep Focus left on past waking adds a short late-morning
    segment, and spanning to it inflated a 7h30 night to 9h45. Inside a real
    night every gap from this source is exactly 15 minutes."""
    result = parse(
        sleep(
            ["Asleep", "Asleep", "Asleep"],
            ["2026-09-02 01:00:00", "2026-09-02 05:15:00", "2026-09-02 10:15:00"],
            ["2026-09-02 05:00:00", "2026-09-02 08:30:00", "2026-09-02 10:45:00"],
        )
    )
    assert result.ok, "a nap is not an error"
    assert result.metrics[0].value == 450, "01:00 -> 08:30, the 10:15 nap set aside"
    assert "set aside" in result.warnings[0]
    assert "10:15-10:45" in result.warnings[0]


def test_the_quarter_hour_seams_inside_a_night_are_still_spanned():
    result = parse(
        sleep(
            ["Asleep", "Asleep"],
            ["2026-09-09 23:30:00", "2026-09-10 05:15:00"],
            ["2026-09-10 05:00:00", "2026-09-10 06:00:00"],
        )
    )
    assert result.metrics[0].value == 390
    assert result.warnings == []


def test_the_longest_episode_wins_not_the_first():
    result = parse(
        sleep(
            ["Asleep", "Asleep"],
            ["2026-09-02 22:00:00", "2026-09-03 01:00:00"],
            ["2026-09-02 22:30:00", "2026-09-03 07:00:00"],
        )
    )
    assert result.metrics[0].value == 360


def test_a_night_too_short_to_be_one_is_flagged_but_kept():
    """Observed: a night the phone missed entirely, leaving only a 07:30-09:15
    morning segment. The figure is real; reading it as a night is the error."""
    result = parse(
        sleep(["Asleep"], ["2026-09-05 07:30:00"], ["2026-09-05 09:15:00"])
    )
    assert result.ok
    assert result.metrics[0].value == 105, "kept -- it is what Health holds"
    assert "short for a night" in result.warnings[0]
