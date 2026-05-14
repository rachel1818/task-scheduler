"""
Unit tests for pure helper functions in routes.py.

parse_estimated_time, validate_task_fields, format_minutes, and
days_remaining_for are all stateless or accept plain objects —
no database or Flask app context is required.
"""
import pytest
from models import AppState
from routes import (
    parse_estimated_time,
    validate_task_fields,
    format_minutes,
    days_remaining_for,
)


# ── parse_estimated_time ──────────────────────────────────────────────────────

class TestParseEstimatedTime:

    @pytest.mark.parametrize("value,expected_mins", [
        ("00:01",  1),
        ("00:30", 30),
        ("01:00", 60),
        ("01:30", 90),
        ("02:15", 135),
        ("10:00", 600),
        ("99:59", 99 * 60 + 59),
    ])
    def test_valid_formats(self, value, expected_mins):
        mins, err = parse_estimated_time(value)
        assert err is None
        assert mins == expected_mins

    def test_zero_time_returns_error(self):
        mins, err = parse_estimated_time("00:00")
        assert mins is None
        assert "at least 1 minute" in err

    @pytest.mark.parametrize("bad_value", [
        "",
        "   ",
        "1:30",       # missing leading zero
        "1:3",        # wrong format
        "abc",
        "01-30",      # wrong separator
        "01:30:00",   # too many segments
        None,
    ])
    def test_invalid_format_returns_error(self, bad_value):
        mins, err = parse_estimated_time(bad_value)
        assert mins is None
        assert err is not None

    def test_whitespace_stripped_before_validation(self):
        mins, err = parse_estimated_time("  01:30  ")
        assert err is None
        assert mins == 90

    def test_error_message_mentions_format(self):
        _, err = parse_estimated_time("bad")
        assert "HH:MM" in err


# ── validate_task_fields ──────────────────────────────────────────────────────

class TestValidateTaskFields:

    def test_all_valid_returns_no_errors(self):
        errs = validate_task_fields("Buy groceries", "00:30", "3", "high")
        assert errs == []

    # task_name -----------------------------------------------------------

    def test_empty_name_returns_error(self):
        errs = validate_task_fields("", "01:00", "3", "medium")
        fields = [f for f, _ in errs]
        assert "task_name" in fields

    def test_whitespace_only_name_returns_error(self):
        errs = validate_task_fields("   ", "01:00", "3", "medium")
        fields = [f for f, _ in errs]
        assert "task_name" in fields

    def test_none_name_returns_error(self):
        errs = validate_task_fields(None, "01:00", "3", "medium")
        fields = [f for f, _ in errs]
        assert "task_name" in fields

    # estimated_time -------------------------------------------------------

    def test_invalid_time_returns_error(self):
        errs = validate_task_fields("Task", "bad", "3", "low")
        fields = [f for f, _ in errs]
        assert "estimated_time" in fields

    def test_zero_time_returns_error(self):
        errs = validate_task_fields("Task", "00:00", "3", "low")
        fields = [f for f, _ in errs]
        assert "estimated_time" in fields

    # days_to_finish -------------------------------------------------------

    def test_zero_days_returns_error(self):
        errs = validate_task_fields("Task", "01:00", "0", "medium")
        fields = [f for f, _ in errs]
        assert "days_to_finish" in fields

    def test_negative_days_returns_error(self):
        errs = validate_task_fields("Task", "01:00", "-1", "medium")
        fields = [f for f, _ in errs]
        assert "days_to_finish" in fields

    def test_non_numeric_days_returns_error(self):
        errs = validate_task_fields("Task", "01:00", "abc", "medium")
        fields = [f for f, _ in errs]
        assert "days_to_finish" in fields

    def test_none_days_returns_error(self):
        errs = validate_task_fields("Task", "01:00", None, "medium")
        fields = [f for f, _ in errs]
        assert "days_to_finish" in fields

    def test_one_day_is_valid(self):
        errs = validate_task_fields("Task", "01:00", "1", "medium")
        assert errs == []

    # priority -------------------------------------------------------------

    @pytest.mark.parametrize("bad_priority", ["", "urgent", "HIGH", "critical", None, "0"])
    def test_invalid_priority_returns_error(self, bad_priority):
        errs = validate_task_fields("Task", "01:00", "3", bad_priority)
        fields = [f for f, _ in errs]
        assert "priority" in fields

    @pytest.mark.parametrize("good_priority", ["high", "medium", "low"])
    def test_valid_priorities_accepted(self, good_priority):
        errs = validate_task_fields("Task", "01:00", "3", good_priority)
        assert errs == []

    # multiple errors at once ----------------------------------------------

    def test_multiple_invalid_fields_returns_multiple_errors(self):
        errs = validate_task_fields("", "bad", "0", "invalid")
        fields = [f for f, _ in errs]
        assert "task_name" in fields
        assert "estimated_time" in fields
        assert "days_to_finish" in fields
        assert "priority" in fields


# ── format_minutes ────────────────────────────────────────────────────────────

class TestFormatMinutes:

    def test_zero_or_negative_returns_empty_string(self):
        assert format_minutes(0) == ""
        assert format_minutes(-5) == ""

    def test_minutes_only(self):
        assert format_minutes(1) == "~1m"
        assert format_minutes(45) == "~45m"
        assert format_minutes(59) == "~59m"

    def test_hours_only(self):
        assert format_minutes(60) == "~1h"
        assert format_minutes(120) == "~2h"
        assert format_minutes(180) == "~3h"

    def test_hours_and_minutes(self):
        assert format_minutes(61) == "~1h 1m"
        assert format_minutes(90) == "~1h 30m"
        assert format_minutes(150) == "~2h 30m"
        assert format_minutes(125) == "~2h 5m"

    def test_large_values(self):
        result = format_minutes(600)   # 10 hours
        assert result == "~10h"
        result = format_minutes(605)   # 10h 5m
        assert result == "~10h 5m"


# ── days_remaining_for ────────────────────────────────────────────────────────

class TestDaysRemainingFor:

    def _make_state(self, total_days, current_day):
        """Create an AppState-like object without persisting to DB."""
        state = AppState.__new__(AppState)
        state.total_days = total_days
        state.current_day = current_day
        return state

    def test_no_total_days_returns_one(self):
        state = self._make_state(total_days=None, current_day=1)
        assert days_remaining_for(state) == 1

    def test_first_day_of_schedule(self):
        state = self._make_state(total_days=5, current_day=1)
        assert days_remaining_for(state) == 5

    def test_middle_of_schedule(self):
        state = self._make_state(total_days=5, current_day=3)
        assert days_remaining_for(state) == 3   # 5 - 3 + 1 = 3

    def test_last_day(self):
        state = self._make_state(total_days=5, current_day=5)
        assert days_remaining_for(state) == 1

    def test_past_last_day_clamped_to_one(self):
        """current_day > total_days → max(1, …) clamps to 1."""
        state = self._make_state(total_days=3, current_day=10)
        assert days_remaining_for(state) == 1
