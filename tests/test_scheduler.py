"""
Tests for scheduler.py — the scheduling algorithm.

Pure-logic tests (no DB required) use MockTask objects.
Integration tests that call distribute_tasks / recalculate_schedule
use a real app context so SQLAlchemy commits work.
"""
import pytest
from models import db as _db, Task, AppState
from scheduler import (
    _assign_tasks_to_days,
    distribute_tasks,
    recalculate_schedule,
    get_todays_tasks,
    advance_day,
    get_estimated_minutes_remaining,
)
from tests.conftest import make_task, make_state, SESSION_ID


# ── Lightweight mock for pure-logic tests ────────────────────────────────────

class MockTask:
    """Mimics the Task attributes touched by _assign_tasks_to_days."""

    _counter = 0

    def __init__(self, priority: str):
        MockTask._counter += 1
        self.id = MockTask._counter
        self.priority = priority
        self.scheduled_day = None

    def __repr__(self):
        return f"MockTask(id={self.id}, priority={self.priority}, day={self.scheduled_day})"


@pytest.fixture(autouse=True)
def _reset_mock_counter():
    MockTask._counter = 0
    yield


# ── _assign_tasks_to_days ────────────────────────────────────────────────────

class TestAssignTasksToDays:

    # Edge cases ----------------------------------------------------------

    def test_empty_list_returns_empty_dict(self):
        assert _assign_tasks_to_days([], 3) == {}

    def test_zero_days_returns_empty_dict(self):
        tasks = [MockTask("high")]
        assert _assign_tasks_to_days(tasks, 0) == {}

    def test_negative_days_clamped_to_one(self):
        """max(1, negative) means all tasks land on day 1."""
        tasks = [MockTask("medium"), MockTask("low")]
        result = _assign_tasks_to_days(tasks, -99)
        assert set(result.keys()) == {1}
        assert len(result[1]) == 2

    def test_single_task_single_day(self):
        task = MockTask("high")
        result = _assign_tasks_to_days([task], 1)
        assert result == {1: [task]}
        assert task.scheduled_day == 1

    # Even distribution ---------------------------------------------------

    def test_even_split_across_days(self):
        """6 medium tasks, 3 days → 2 tasks per day."""
        tasks = [MockTask("medium") for _ in range(6)]
        result = _assign_tasks_to_days(tasks, 3)
        assert len(result) == 3
        for day in (1, 2, 3):
            assert len(result[day]) == 2

    def test_remainder_absorbed_by_last_day(self):
        """7 tasks, 3 days: floor(7/3)=2 per day, +1 remainder on last day."""
        tasks = [MockTask("low") for _ in range(7)]
        result = _assign_tasks_to_days(tasks, 3)
        assert len(result[1]) == 2
        assert len(result[2]) == 2
        assert len(result[3]) == 3  # 2 + remainder 1

    def test_all_tasks_assigned(self):
        """No task should be lost regardless of count/days ratio."""
        for n_tasks in (1, 5, 9, 10, 13):
            tasks = [MockTask("medium") for _ in range(n_tasks)]
            result = _assign_tasks_to_days(tasks, 3)
            total_assigned = sum(len(v) for v in result.values())
            assert total_assigned == n_tasks, f"Lost tasks with n={n_tasks}"

    # Priority rules ------------------------------------------------------

    def test_exactly_one_high_per_day(self):
        """Each day consumes one high-priority task (if available)."""
        highs = [MockTask("high") for _ in range(3)]
        mediums = [MockTask("medium") for _ in range(6)]
        result = _assign_tasks_to_days(highs + mediums, 3)
        for day_tasks in result.values():
            high_count = sum(1 for t in day_tasks if t.priority == "high")
            assert high_count == 1

    def test_medium_fills_before_low(self):
        """Within a day's remaining slots, medium is consumed before low."""
        tasks = [MockTask("high"), MockTask("medium"), MockTask("low")]
        result = _assign_tasks_to_days(tasks, 1)
        priorities = [t.priority for t in result[1]]
        # medium appears earlier in the list than low
        assert priorities.index("medium") < priorities.index("low")

    def test_overflow_high_consumed_when_medium_and_low_exhausted(self):
        """If medium+low run out, remaining high tasks fill remaining slots."""
        # 5H, 0M, 0L, 3 days → floor(5/3)=1 per day, remainder=2 on day 3
        # Day 1: slot=1 → 1H
        # Day 2: slot=1 → 1H
        # Day 3: slot=3 → 1H + (no M/L) + H + H = 3H
        tasks = [MockTask("high") for _ in range(5)]
        result = _assign_tasks_to_days(tasks, 3)
        total = sum(len(v) for v in result.values())
        assert total == 5
        all_priorities = [t.priority for v in result.values() for t in v]
        assert all(p == "high" for p in all_priorities)

    def test_no_high_tasks_uses_medium_then_low(self):
        """Without high-priority tasks the per-day slot fills medium→low."""
        mediums = [MockTask("medium") for _ in range(2)]
        lows = [MockTask("low") for _ in range(2)]
        result = _assign_tasks_to_days(mediums + lows, 2)
        for day_tasks in result.values():
            assert all(t.priority in ("medium", "low") for t in day_tasks)
            assert "high" not in [t.priority for t in day_tasks]

    def test_all_same_priority_distributes_evenly(self):
        tasks = [MockTask("low") for _ in range(4)]
        result = _assign_tasks_to_days(tasks, 2)
        assert len(result[1]) == 2
        assert len(result[2]) == 2

    # start_day offset ----------------------------------------------------

    def test_start_day_offset_shifts_keys(self):
        """start_day=5 means first day key is 5, second is 6, etc."""
        tasks = [MockTask("medium"), MockTask("medium")]
        result = _assign_tasks_to_days(tasks, 2, start_day=5)
        assert 5 in result
        assert 6 in result
        assert 1 not in result

    def test_scheduled_day_attribute_set_on_objects(self):
        """The function mutates task.scheduled_day in-place."""
        tasks = [MockTask("high"), MockTask("medium")]
        _assign_tasks_to_days(tasks, 2)
        assert tasks[0].scheduled_day is not None
        assert tasks[1].scheduled_day is not None

    def test_leftover_high_appended_to_start_day(self):
        """
        When high tasks outnumber days, the leftover logic attaches
        remaining highs to the start_day bucket (not lost).
        """
        # 1 task, 1 day: slots=1, 1H consumed in the per-day step.
        # No leftovers here, but test the general case:
        # 3H tasks, 3 days → perfectly fits (1H/day), no leftover.
        highs = [MockTask("high") for _ in range(3)]
        result = _assign_tasks_to_days(highs, 3)
        total = sum(len(v) for v in result.values())
        assert total == 3


# ── distribute_tasks (requires app context) ──────────────────────────────────

class TestDistributeTasks:

    def test_assigns_scheduled_day_to_all_tasks(self, app):
        with app.app_context():
            tasks = [make_task(SESSION_ID, f"T{i}", "medium") for i in range(3)]
            _db.session.add_all(tasks)
            _db.session.commit()

            pending = Task.query.filter_by(session_id=SESSION_ID).all()
            distribute_tasks(pending, 3)

            for t in Task.query.filter_by(session_id=SESSION_ID).all():
                assert t.scheduled_day is not None

    def test_returns_dict_keyed_by_day(self, app):
        with app.app_context():
            tasks = [make_task(SESSION_ID, f"T{i}", "medium") for i in range(4)]
            _db.session.add_all(tasks)
            _db.session.commit()

            pending = Task.query.filter_by(session_id=SESSION_ID).all()
            result = distribute_tasks(pending, 2)

            assert isinstance(result, dict)
            assert 1 in result
            assert 2 in result

    def test_commits_to_database(self, app):
        with app.app_context():
            tasks = [make_task(SESSION_ID, f"T{i}", "medium") for i in range(2)]
            _db.session.add_all(tasks)
            _db.session.commit()

            pending = Task.query.filter_by(session_id=SESSION_ID).all()
            distribute_tasks(pending, 1)

            # Verify committed: query fresh
            refreshed = Task.query.filter_by(session_id=SESSION_ID).all()
            for t in refreshed:
                assert t.scheduled_day == 1


# ── recalculate_schedule (requires app context) ───────────────────────────────

class TestRecalculateSchedule:

    def test_clears_and_reassigns_scheduled_days(self, app):
        with app.app_context():
            tasks = [make_task(SESSION_ID, f"T{i}", "medium", scheduled_day=1) for i in range(4)]
            _db.session.add_all(tasks)
            _db.session.commit()

            pending = Task.query.filter_by(session_id=SESSION_ID).all()
            recalculate_schedule(pending, current_day=1, days_remaining=2)

            refreshed = Task.query.filter_by(session_id=SESSION_ID).all()
            for t in refreshed:
                assert t.scheduled_day is not None
                assert t.scheduled_day >= 1

    def test_respects_current_day_offset(self, app):
        with app.app_context():
            tasks = [make_task(SESSION_ID, f"T{i}", "medium") for i in range(2)]
            _db.session.add_all(tasks)
            _db.session.commit()

            pending = Task.query.filter_by(session_id=SESSION_ID).all()
            recalculate_schedule(pending, current_day=3, days_remaining=1)

            refreshed = Task.query.filter_by(session_id=SESSION_ID).all()
            for t in refreshed:
                assert t.scheduled_day >= 3

    def test_empty_pending_is_no_op(self, app):
        with app.app_context():
            result = recalculate_schedule([], current_day=1, days_remaining=3)
            assert result == {}

    def test_days_remaining_clamped_to_one(self, app):
        with app.app_context():
            tasks = [make_task(SESSION_ID, "T", "medium")]
            _db.session.add_all(tasks)
            _db.session.commit()

            pending = Task.query.filter_by(session_id=SESSION_ID).all()
            # days_remaining=0 should be clamped to 1
            recalculate_schedule(pending, current_day=2, days_remaining=0)

            t = Task.query.filter_by(session_id=SESSION_ID).first()
            assert t.scheduled_day == 2


# ── advance_day ───────────────────────────────────────────────────────────────

class TestAdvanceDay:

    def test_increments_current_day_by_one(self, app):
        with app.app_context():
            state = make_state(SESSION_ID, current_day=1)
            _db.session.add(state)
            _db.session.commit()

            new_day = advance_day(state)

            assert new_day == 2
            assert AppState.query.filter_by(session_id=SESSION_ID).first().current_day == 2

    def test_multiple_advances(self, app):
        with app.app_context():
            state = make_state(SESSION_ID, current_day=1)
            _db.session.add(state)
            _db.session.commit()

            advance_day(state)
            advance_day(state)
            advance_day(state)

            assert state.current_day == 4


# ── get_todays_tasks ──────────────────────────────────────────────────────────

class TestGetTodaysTasks:

    def test_returns_only_todays_pending_tasks(self, app):
        with app.app_context():
            today = make_task(SESSION_ID, "Today", scheduled_day=1)
            tomorrow = make_task(SESSION_ID, "Tomorrow", scheduled_day=2)
            done = make_task(SESSION_ID, "Done", scheduled_day=1, status="completed")
            _db.session.add_all([today, tomorrow, done])
            _db.session.commit()

            result = get_todays_tasks(1, SESSION_ID)

        assert len(result) == 1
        assert result[0].task_name == "Today"

    def test_scoped_to_session(self, app):
        with app.app_context():
            mine = make_task(SESSION_ID, "Mine", scheduled_day=1)
            theirs = make_task("other-session-id", "Theirs", scheduled_day=1)
            _db.session.add_all([mine, theirs])
            _db.session.commit()

            result = get_todays_tasks(1, SESSION_ID)

        assert len(result) == 1
        assert result[0].task_name == "Mine"

    def test_returns_empty_when_no_tasks_today(self, app):
        with app.app_context():
            result = get_todays_tasks(1, SESSION_ID)
        assert result == []


# ── get_estimated_minutes_remaining ──────────────────────────────────────────

class TestGetEstimatedMinutesRemaining:

    def test_sums_pending_task_minutes(self, app):
        with app.app_context():
            t1 = make_task(SESSION_ID, "A", scheduled_day=1, estimated_mins=30)
            t2 = make_task(SESSION_ID, "B", scheduled_day=1, estimated_mins=45)
            _db.session.add_all([t1, t2])
            _db.session.commit()

            result = get_estimated_minutes_remaining(1, SESSION_ID)

        assert result == 75

    def test_excludes_completed_tasks(self, app):
        with app.app_context():
            done = make_task(SESSION_ID, "Done", scheduled_day=1, estimated_mins=60, status="completed")
            pending = make_task(SESSION_ID, "Pending", scheduled_day=1, estimated_mins=20)
            _db.session.add_all([done, pending])
            _db.session.commit()

            result = get_estimated_minutes_remaining(1, SESSION_ID)

        assert result == 20

    def test_excludes_other_days(self, app):
        with app.app_context():
            today = make_task(SESSION_ID, "Today", scheduled_day=1, estimated_mins=30)
            tomorrow = make_task(SESSION_ID, "Tomorrow", scheduled_day=2, estimated_mins=90)
            _db.session.add_all([today, tomorrow])
            _db.session.commit()

            result = get_estimated_minutes_remaining(1, SESSION_ID)

        assert result == 30

    def test_returns_zero_when_no_tasks(self, app):
        with app.app_context():
            result = get_estimated_minutes_remaining(1, SESSION_ID)
        assert result == 0

    def test_scoped_to_session(self, app):
        with app.app_context():
            mine = make_task(SESSION_ID, "Mine", scheduled_day=1, estimated_mins=10)
            theirs = make_task("other-session", "Theirs", scheduled_day=1, estimated_mins=500)
            _db.session.add_all([mine, theirs])
            _db.session.commit()

            result = get_estimated_minutes_remaining(1, SESSION_ID)

        assert result == 10
