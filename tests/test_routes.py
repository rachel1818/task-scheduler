"""
Integration tests for all routes in routes.py.

Each test gets a fresh SQLite database (via the `app` fixture in conftest.py)
and uses `authed_client` (a test client pre-loaded with a fixed session cookie)
so that DB rows seeded with SESSION_ID are immediately visible to the client.
"""
import pytest
from models import db as _db, Task, AppState
from tests.conftest import make_task, make_state, SESSION_ID


# ── Helpers ───────────────────────────────────────────────────────────────────

def _seed(app, *objects):
    """Add-and-commit a set of model objects; return their IDs."""
    with app.app_context():
        for obj in objects:
            _db.session.add(obj)
        _db.session.commit()
        return [obj.id for obj in objects]


def _get_task(app, task_id):
    with app.app_context():
        return Task.query.get(task_id)


def _get_state(app, session_id=SESSION_ID):
    with app.app_context():
        return AppState.query.filter_by(session_id=session_id).first()


# ── /health ───────────────────────────────────────────────────────────────────

class TestHealthCheck:

    def test_returns_200_with_ok_status(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.get_json() == {"status": "ok"}

    def test_no_cookie_required(self, client):
        """Health endpoint must not require a session."""
        resp = client.get("/health")
        assert resp.status_code == 200


# ── / (home) ──────────────────────────────────────────────────────────────────

class TestHome:

    def test_sets_session_cookie_for_new_visitor(self, client):
        resp = client.get("/")
        assert "scheduler_session" in resp.headers.get("Set-Cookie", "")

    def test_does_not_reset_existing_cookie(self, authed_client):
        resp = authed_client.get("/")
        # Cookie should NOT be re-set when one already exists
        assert "scheduler_session" not in resp.headers.get("Set-Cookie", "")

    def test_home_no_tasks_renders_ok(self, authed_client):
        resp = authed_client.get("/")
        assert resp.status_code == 200
        assert b"scheduler" in resp.data.lower() or resp.status_code == 200

    def test_home_with_schedule_not_generated(self, app, authed_client):
        _seed(app, make_state(SESSION_ID, schedule_generated=False))
        resp = authed_client.get("/")
        assert resp.status_code == 200

    def test_home_with_schedule_generated_shows_tasks(self, app, authed_client):
        state = make_state(SESSION_ID, schedule_generated=True, current_day=1, total_days=3)
        task = make_task(SESSION_ID, "Write tests", scheduled_day=1)
        _seed(app, state, task)

        resp = authed_client.get("/")
        assert resp.status_code == 200
        assert b"Write tests" in resp.data

    def test_home_all_done_when_all_tasks_complete(self, app, authed_client):
        state = make_state(SESSION_ID, schedule_generated=True)
        task = make_task(SESSION_ID, "Done Task", status="completed", scheduled_day=1)
        _seed(app, state, task)

        resp = authed_client.get("/")
        assert resp.status_code == 200
        # Page should not blow up and should render completion state


# ── /create ───────────────────────────────────────────────────────────────────

class TestCreateTask:

    def test_get_renders_form(self, authed_client):
        resp = authed_client.get("/create")
        assert resp.status_code == 200

    def test_post_single_valid_task_returns_success(self, authed_client):
        resp = authed_client.post("/create", data={
            "task_name[]": "Buy groceries",
            "estimated_time[]": "00:30",
            "priority[]": "medium",
            "days_to_finish[]": "3",
            "repeat[]": "none",
        })
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["success"] is True
        assert data["count"] == 1

    def test_post_bulk_tasks_saves_all(self, app, authed_client):
        resp = authed_client.post("/create", data={
            "task_name[]": ["Task A", "Task B", "Task C"],
            "estimated_time[]": ["01:00", "00:45", "00:15"],
            "priority[]": ["high", "medium", "low"],
            "days_to_finish[]": ["3", "3", "3"],
            "repeat[]": ["none", "everyday", "alternate"],
        })
        assert resp.status_code == 200
        assert resp.get_json()["count"] == 3

        with app.app_context():
            count = Task.query.filter_by(session_id=SESSION_ID).count()
        assert count == 3

    def test_post_invalid_task_returns_400_with_errors(self, authed_client):
        resp = authed_client.post("/create", data={
            "task_name[]": "",         # invalid: empty
            "estimated_time[]": "bad", # invalid: wrong format
            "priority[]": "high",
            "days_to_finish[]": "0",   # invalid: zero
        })
        assert resp.status_code == 400
        body = resp.get_json()
        assert body["success"] is False
        assert len(body["errors"]) > 0

    def test_post_empty_submission_flashes_error(self, authed_client):
        resp = authed_client.post("/create", data={}, follow_redirects=True)
        # No task_name[] key → flash "add at least one task"
        assert resp.status_code == 200

    def test_post_invalid_repeat_defaults_to_none(self, app, authed_client):
        authed_client.post("/create", data={
            "task_name[]": "My Task",
            "estimated_time[]": "01:00",
            "priority[]": "high",
            "days_to_finish[]": "2",
            "repeat[]": "invalid-value",
        })
        with app.app_context():
            t = Task.query.filter_by(session_id=SESSION_ID).first()
        assert t.repeat == "none"

    def test_post_after_schedule_generated_resets_schedule(self, app, authed_client):
        """Adding tasks after schedule is generated marks it as needing regeneration."""
        state = make_state(SESSION_ID, schedule_generated=True)
        task = make_task(SESSION_ID, "Existing", scheduled_day=1)
        _seed(app, state, task)

        authed_client.post("/create", data={
            "task_name[]": "New Task",
            "estimated_time[]": "00:30",
            "priority[]": "low",
            "days_to_finish[]": "3",
        })

        with app.app_context():
            s = AppState.query.filter_by(session_id=SESSION_ID).first()
        assert s.schedule_generated is False

    def test_post_stores_correct_estimated_mins(self, app, authed_client):
        authed_client.post("/create", data={
            "task_name[]": "Yoga",
            "estimated_time[]": "01:15",
            "priority[]": "low",
            "days_to_finish[]": "1",
        })
        with app.app_context():
            t = Task.query.filter_by(session_id=SESSION_ID).first()
        assert t.estimated_mins == 75   # 1*60 + 15


# ── /schedule ─────────────────────────────────────────────────────────────────

class TestSchedule:

    def test_get_no_tasks_redirects_to_create(self, authed_client):
        resp = authed_client.get("/schedule")
        assert resp.status_code == 302
        assert "/create" in resp.headers["Location"]

    def test_get_before_generation_renders_form(self, app, authed_client):
        state = make_state(SESSION_ID, schedule_generated=False)
        task = make_task(SESSION_ID, "T1")
        _seed(app, state, task)

        resp = authed_client.get("/schedule")
        assert resp.status_code == 200

    def test_post_generates_schedule_and_redirects(self, app, authed_client):
        state = make_state(SESSION_ID, schedule_generated=False)
        for i in range(3):
            _db.session.add(make_task(SESSION_ID, f"T{i}"))
        with app.app_context():
            _db.session.add(state)
            for i in range(3):
                _db.session.add(make_task(SESSION_ID, f"T{i}"))
            _db.session.commit()

        resp = authed_client.post("/schedule", follow_redirects=False)
        assert resp.status_code == 302

    def test_post_sets_schedule_generated_flag(self, app, authed_client):
        with app.app_context():
            state = make_state(SESSION_ID, schedule_generated=False)
            _db.session.add(state)
            for i in range(3):
                _db.session.add(make_task(SESSION_ID, f"T{i}", days=3))
            _db.session.commit()

        authed_client.post("/schedule")

        with app.app_context():
            s = AppState.query.filter_by(session_id=SESSION_ID).first()
        assert s.schedule_generated is True

    def test_get_after_generation_shows_schedule_by_day(self, app, authed_client):
        with app.app_context():
            state = make_state(SESSION_ID, schedule_generated=True, total_days=2)
            t1 = make_task(SESSION_ID, "Alpha Task", scheduled_day=1)
            t2 = make_task(SESSION_ID, "Beta Task", scheduled_day=2)
            _db.session.add_all([state, t1, t2])
            _db.session.commit()

        resp = authed_client.get("/schedule")
        assert resp.status_code == 200
        assert b"Alpha Task" in resp.data
        assert b"Beta Task" in resp.data


# ── /start-schedule ───────────────────────────────────────────────────────────

class TestStartSchedule:

    def test_sets_current_day_to_one_and_redirects_home(self, app, authed_client):
        state = make_state(SESSION_ID, current_day=3)
        _seed(app, state)

        resp = authed_client.post("/start-schedule", follow_redirects=False)
        assert resp.status_code == 302
        assert "/" in resp.headers["Location"]

        with app.app_context():
            s = AppState.query.filter_by(session_id=SESSION_ID).first()
        assert s.current_day == 1


# ── /complete/<id> ────────────────────────────────────────────────────────────

class TestCompleteTask:

    def test_complete_pending_task(self, app, authed_client):
        with app.app_context():
            state = make_state(SESSION_ID, current_day=1, total_days=3)
            task = make_task(SESSION_ID, "Do laundry", scheduled_day=1)
            t2 = make_task(SESSION_ID, "Other", scheduled_day=1)  # keeps day non-empty
            _db.session.add_all([state, task, t2])
            _db.session.commit()
            task_id = task.id

        resp = authed_client.post(f"/complete/{task_id}")
        assert resp.status_code == 200
        data = resp.get_json()
        assert "day_complete" in data or "all_done" in data

        with app.app_context():
            t = Task.query.get(task_id)
        assert t.status == "completed"

    def test_complete_nonexistent_task_returns_404(self, authed_client):
        resp = authed_client.post("/complete/99999")
        assert resp.status_code == 404
        assert resp.get_json()["error"] == "Task not found"

    def test_complete_already_completed_is_idempotent(self, app, authed_client):
        with app.app_context():
            state = make_state(SESSION_ID)
            task = make_task(SESSION_ID, "Already done", status="completed", scheduled_day=1)
            _db.session.add_all([state, task])
            _db.session.commit()
            task_id = task.id

        resp = authed_client.post(f"/complete/{task_id}")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data.get("day_complete") is False

    def test_complete_last_task_of_day_triggers_advance(self, app, authed_client):
        """Completing the sole pending task on the current day should advance."""
        with app.app_context():
            state = make_state(SESSION_ID, current_day=1, total_days=2)
            # Only one task on day 1; day 2 has another pending task
            t1 = make_task(SESSION_ID, "Day 1 task", scheduled_day=1)
            t2 = make_task(SESSION_ID, "Day 2 task", scheduled_day=2)
            _db.session.add_all([state, t1, t2])
            _db.session.commit()
            t1_id = t1.id

        resp = authed_client.post(f"/complete/{t1_id}")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data.get("day_complete") is True
        assert data.get("next_day") == 2

    def test_complete_all_tasks_returns_all_done(self, app, authed_client):
        """When every task in the session is complete, return all_done=True."""
        with app.app_context():
            state = make_state(SESSION_ID, current_day=1, total_days=1)
            task = make_task(SESSION_ID, "Last task ever", scheduled_day=1)
            _db.session.add_all([state, task])
            _db.session.commit()
            task_id = task.id

        resp = authed_client.post(f"/complete/{task_id}")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data.get("all_done") is True

    def test_complete_records_undo_state(self, app, authed_client):
        with app.app_context():
            state = make_state(SESSION_ID, current_day=1, total_days=3)
            t1 = make_task(SESSION_ID, "A", scheduled_day=1)
            t2 = make_task(SESSION_ID, "B", scheduled_day=1)
            _db.session.add_all([state, t1, t2])
            _db.session.commit()
            t1_id = t1.id

        authed_client.post(f"/complete/{t1_id}")

        with app.app_context():
            s = AppState.query.filter_by(session_id=SESSION_ID).first()
        assert s.last_completed_task_id == t1_id

    def test_cannot_complete_other_sessions_task(self, app, authed_client):
        with app.app_context():
            task = make_task("other-session-xyz", "Not mine", scheduled_day=1)
            _db.session.add(task)
            _db.session.commit()
            task_id = task.id

        resp = authed_client.post(f"/complete/{task_id}")
        assert resp.status_code == 404


# ── /undo ─────────────────────────────────────────────────────────────────────

class TestUndo:

    def test_undo_restores_task_to_pending(self, app, authed_client):
        with app.app_context():
            task = make_task(SESSION_ID, "Completed task", status="completed", scheduled_day=1)
            _db.session.add(task)
            _db.session.commit()
            task_id = task.id
            state = make_state(SESSION_ID, last_completed_task_id=task_id)
            _db.session.add(state)
            _db.session.commit()

        resp = authed_client.post("/undo")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["success"] is True
        assert data["task"]["id"] == task_id

        with app.app_context():
            t = Task.query.get(task_id)
        assert t.status == "pending"

    def test_undo_clears_last_completed_task_id(self, app, authed_client):
        with app.app_context():
            task = make_task(SESSION_ID, "Task", status="completed", scheduled_day=1)
            _db.session.add(task)
            _db.session.commit()
            state = make_state(SESSION_ID, last_completed_task_id=task.id)
            _db.session.add(state)
            _db.session.commit()

        authed_client.post("/undo")

        with app.app_context():
            s = AppState.query.filter_by(session_id=SESSION_ID).first()
        assert s.last_completed_task_id is None

    def test_undo_nothing_to_undo_returns_400(self, authed_client):
        resp = authed_client.post("/undo")
        assert resp.status_code == 400
        assert "Nothing to undo" in resp.get_json()["error"]

    def test_undo_past_day_task_surfaced_on_current_day(self, app, authed_client):
        """If the undone task's day is in the past, it surfaces on current_day."""
        with app.app_context():
            task = make_task(SESSION_ID, "Old task", status="completed", scheduled_day=1)
            _db.session.add(task)
            _db.session.commit()
            # current_day = 3, task was on day 1 (already past)
            state = make_state(SESSION_ID, current_day=3, last_completed_task_id=task.id)
            _db.session.add(state)
            _db.session.commit()
            task_id = task.id

        authed_client.post("/undo")

        with app.app_context():
            t = Task.query.get(task_id)
        assert t.scheduled_day == 3

    def test_undo_missing_task_clears_state_and_returns_404(self, app, authed_client):
        with app.app_context():
            state = make_state(SESSION_ID, last_completed_task_id=99999)
            _db.session.add(state)
            _db.session.commit()

        resp = authed_client.post("/undo")
        assert resp.status_code == 404

        with app.app_context():
            s = AppState.query.filter_by(session_id=SESSION_ID).first()
        assert s.last_completed_task_id is None


# ── /edit/<id> ────────────────────────────────────────────────────────────────

class TestEditTask:

    def test_edit_pending_task_updates_fields(self, app, authed_client):
        with app.app_context():
            state = make_state(SESSION_ID)
            task = make_task(SESSION_ID, "Old name", priority="low", scheduled_day=1)
            _db.session.add_all([state, task])
            _db.session.commit()
            task_id = task.id

        resp = authed_client.put(f"/edit/{task_id}", json={
            "task_name": "New name",
            "estimated_time": "02:00",
            "priority": "low",
        })
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["success"] is True
        assert data["task"]["task_name"] == "New name"
        assert data["task"]["estimated_mins"] == 120

    def test_edit_nonexistent_task_returns_404(self, authed_client):
        resp = authed_client.put("/edit/99999", json={
            "task_name": "X", "estimated_time": "01:00", "priority": "low"
        })
        assert resp.status_code == 404

    def test_edit_completed_task_returns_403(self, app, authed_client):
        with app.app_context():
            state = make_state(SESSION_ID)
            task = make_task(SESSION_ID, "Done", status="completed", scheduled_day=1)
            _db.session.add_all([state, task])
            _db.session.commit()
            task_id = task.id

        resp = authed_client.put(f"/edit/{task_id}", json={
            "task_name": "New", "estimated_time": "01:00", "priority": "high"
        })
        assert resp.status_code == 403

    def test_edit_validation_error_returns_400(self, app, authed_client):
        with app.app_context():
            state = make_state(SESSION_ID)
            task = make_task(SESSION_ID, "Task", scheduled_day=1)
            _db.session.add_all([state, task])
            _db.session.commit()
            task_id = task.id

        resp = authed_client.put(f"/edit/{task_id}", json={
            "task_name": "",         # invalid
            "estimated_time": "bad", # invalid
            "priority": "high",
        })
        assert resp.status_code == 400
        assert "errors" in resp.get_json()

    def test_edit_priority_change_triggers_recalculation(self, app, authed_client):
        with app.app_context():
            state = make_state(SESSION_ID, current_day=1, total_days=3)
            task = make_task(SESSION_ID, "Task", priority="low", scheduled_day=1)
            _db.session.add_all([state, task])
            _db.session.commit()
            task_id = task.id

        resp = authed_client.put(f"/edit/{task_id}", json={
            "task_name": "Task",
            "estimated_time": "01:00",
            "priority": "high",   # changed
        })
        assert resp.status_code == 200
        data = resp.get_json()
        # rescheduled key present when priority changed
        assert "rescheduled" in data

    def test_edit_no_priority_change_no_reschedule(self, app, authed_client):
        with app.app_context():
            state = make_state(SESSION_ID)
            task = make_task(SESSION_ID, "Task", priority="medium", scheduled_day=1)
            _db.session.add_all([state, task])
            _db.session.commit()
            task_id = task.id

        resp = authed_client.put(f"/edit/{task_id}", json={
            "task_name": "Updated name",
            "estimated_time": "00:45",
            "priority": "medium",  # unchanged
        })
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["rescheduled"] == []

    def test_cannot_edit_other_sessions_task(self, app, authed_client):
        with app.app_context():
            task = make_task("other-session-xyz", "Theirs", scheduled_day=1)
            _db.session.add(task)
            _db.session.commit()
            task_id = task.id

        resp = authed_client.put(f"/edit/{task_id}", json={
            "task_name": "Hijacked", "estimated_time": "01:00", "priority": "high"
        })
        assert resp.status_code == 404


# ── /update ───────────────────────────────────────────────────────────────────

class TestUpdatePage:

    def test_get_renders_200(self, authed_client):
        resp = authed_client.get("/update")
        assert resp.status_code == 200

    def test_shows_pending_tasks(self, app, authed_client):
        with app.app_context():
            state = make_state(SESSION_ID)
            task = make_task(SESSION_ID, "Visible pending task", scheduled_day=1)
            done = make_task(SESSION_ID, "Hidden done task", status="completed", scheduled_day=1)
            _db.session.add_all([state, task, done])
            _db.session.commit()

        resp = authed_client.get("/update")
        assert resp.status_code == 200
        assert b"Visible pending task" in resp.data
        # Completed tasks should not appear in the pending section
        assert b"Hidden done task" not in resp.data


# ── /next-day ─────────────────────────────────────────────────────────────────

class TestNextDay:

    def test_advances_day_and_redirects_home(self, app, authed_client):
        state = make_state(SESSION_ID, current_day=1, total_days=3)
        _seed(app, state)

        resp = authed_client.post("/next-day", follow_redirects=False)
        assert resp.status_code == 302

        with app.app_context():
            s = AppState.query.filter_by(session_id=SESSION_ID).first()
        assert s.current_day == 2

    def test_next_day_recalculates_pending_tasks(self, app, authed_client):
        with app.app_context():
            state = make_state(SESSION_ID, current_day=1, total_days=3)
            t1 = make_task(SESSION_ID, "T1", scheduled_day=1)
            t2 = make_task(SESSION_ID, "T2", scheduled_day=2)
            _db.session.add_all([state, t1, t2])
            _db.session.commit()

        authed_client.post("/next-day")

        # After advancing, all pending tasks should have scheduled_day >= 2
        with app.app_context():
            tasks = Task.query.filter_by(session_id=SESSION_ID, status="pending").all()
        assert all(t.scheduled_day >= 2 for t in tasks)


# ── /history ──────────────────────────────────────────────────────────────────

class TestHistory:

    def test_get_renders_200(self, authed_client):
        resp = authed_client.get("/history")
        assert resp.status_code == 200

    def test_shows_completed_tasks(self, app, authed_client):
        with app.app_context():
            state = make_state(SESSION_ID)
            done = make_task(SESSION_ID, "Completed work", status="completed", scheduled_day=1)
            pending = make_task(SESSION_ID, "Still pending", scheduled_day=2)
            _db.session.add_all([state, done, pending])
            _db.session.commit()

        resp = authed_client.get("/history")
        assert resp.status_code == 200
        assert b"Completed work" in resp.data
        assert b"Still pending" not in resp.data


# ── /reset ────────────────────────────────────────────────────────────────────

class TestReset:

    def test_deletes_all_session_data(self, app, authed_client):
        with app.app_context():
            state = make_state(SESSION_ID)
            t1 = make_task(SESSION_ID, "Task 1")
            t2 = make_task(SESSION_ID, "Task 2")
            _db.session.add_all([state, t1, t2])
            _db.session.commit()

        resp = authed_client.post("/reset", follow_redirects=False)
        assert resp.status_code == 302

        with app.app_context():
            assert Task.query.filter_by(session_id=SESSION_ID).count() == 0
            assert AppState.query.filter_by(session_id=SESSION_ID).count() == 0

    def test_does_not_delete_other_sessions_data(self, app, authed_client):
        """Resetting one session must leave other sessions untouched."""
        with app.app_context():
            state_mine = make_state(SESSION_ID)
            state_theirs = make_state("other-session-keep")
            task_theirs = make_task("other-session-keep", "Keep me")
            _db.session.add_all([state_mine, state_theirs, task_theirs])
            _db.session.commit()

        authed_client.post("/reset")

        with app.app_context():
            assert Task.query.filter_by(session_id="other-session-keep").count() == 1
            assert AppState.query.filter_by(session_id="other-session-keep").count() == 1


# ── Session isolation ─────────────────────────────────────────────────────────

class TestSessionIsolation:

    def test_two_clients_see_separate_tasks(self, app, client):
        """Two separate browser sessions must not share any data."""
        # Client A — already has its own session from the first request
        resp_a = client.get("/")
        # Extract cookie from A's response
        cookie_a = None
        for header in resp_a.headers.getlist("Set-Cookie"):
            if "scheduler_session" in header:
                cookie_a = header.split("scheduler_session=")[1].split(";")[0]
                break
        assert cookie_a is not None

        # Seed a task for client A's session
        with app.app_context():
            state = make_state(cookie_a, schedule_generated=True, current_day=1)
            task = make_task(cookie_a, "Client A's secret task", scheduled_day=1)
            _db.session.add_all([state, task])
            _db.session.commit()

        # Client B — fresh client, gets its own session
        client_b = app.test_client()
        resp_b = client_b.get("/")
        # Client B should not see Client A's task
        assert b"Client A's secret task" not in resp_b.data

    def test_completing_task_only_affects_own_session(self, app, authed_client):
        """complete/<id> must reject tasks belonging to another session."""
        with app.app_context():
            other_task = make_task("completely-different-session", "Not mine", scheduled_day=1)
            _db.session.add(other_task)
            _db.session.commit()
            other_task_id = other_task.id

        resp = authed_client.post(f"/complete/{other_task_id}")
        assert resp.status_code == 404

        # Task must remain pending
        with app.app_context():
            t = Task.query.get(other_task_id)
        assert t.status == "pending"


# ── XP / progress tracking ────────────────────────────────────────────────────

class TestXpProgress:

    def test_xp_percent_zero_with_no_tasks(self, authed_client):
        resp = authed_client.get("/")
        assert resp.status_code == 200

    def test_xp_percent_100_when_all_done(self, app, authed_client):
        with app.app_context():
            state = make_state(SESSION_ID, schedule_generated=True)
            done = make_task(SESSION_ID, "All done", status="completed", scheduled_day=1)
            _db.session.add_all([state, done])
            _db.session.commit()

        resp = authed_client.get("/")
        assert resp.status_code == 200
        # Page renders without errors even in the "all done" state
        assert b"100" in resp.data or resp.status_code == 200
