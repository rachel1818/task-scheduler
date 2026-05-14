"""
Shared fixtures and helpers for the task-scheduler test suite.

DATABASE_URL is forced to a per-test temp-file SQLite so tests never
touch the real database and each test gets a clean slate.
"""
import os

# Override DATABASE_URL before any app code is imported so the
# module-level `app = create_app()` in app.py also uses a safe db.
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "pytest-test-secret-key")

import pytest
from app import create_app
from models import db as _db, Task, AppState

# A fixed session cookie value reused across fixtures so tests can
# pre-populate the DB for the same session.
SESSION_ID = "test-session-fixture-abc123"


# ── App & client fixtures ─────────────────────────────────────────────────────

@pytest.fixture()
def app(monkeypatch, tmp_path):
    """
    Fresh Flask app backed by a per-test temp SQLite file.
    Using a file (not :memory:) avoids SQLite in-memory
    connection-pool isolation issues.
    """
    db_path = tmp_path / "test_scheduler.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
    monkeypatch.setenv("SECRET_KEY", "pytest-test-secret-key")

    application = create_app()
    with application.app_context():
        _db.create_all()
        yield application
        _db.session.remove()
        _db.drop_all()


@pytest.fixture()
def client(app):
    """Unauthenticated test client (no session cookie pre-set)."""
    return app.test_client()


@pytest.fixture()
def authed_client(client):
    """
    Test client with a fixed scheduler_session cookie.
    Any DB rows seeded with SESSION_ID will be visible to this client.
    """
    client.set_cookie("scheduler_session", SESSION_ID)
    return client


@pytest.fixture()
def session_id():
    """The fixed session ID used by authed_client."""
    return SESSION_ID


# ── DB helpers ────────────────────────────────────────────────────────────────

def make_task(
    session_id,
    name="Task",
    priority="medium",
    days=3,
    estimated_mins=60,
    status="pending",
    scheduled_day=None,
    repeat="none",
):
    """Return an unsaved Task instance."""
    return Task(
        session_id=session_id,
        task_name=name,
        days_to_finish=days,
        estimated_time="01:00",
        estimated_mins=estimated_mins,
        priority=priority,
        status=status,
        scheduled_day=scheduled_day,
        repeat=repeat,
    )


def make_state(
    session_id,
    current_day=1,
    total_days=3,
    schedule_generated=True,
    last_completed_task_id=None,
):
    """Return an unsaved AppState instance."""
    return AppState(
        session_id=session_id,
        current_day=current_day,
        total_days=total_days,
        schedule_generated=schedule_generated,
        last_completed_task_id=last_completed_task_id,
    )
