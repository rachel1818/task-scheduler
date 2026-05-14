"""
Seed data script — populates the database with 14 sample tasks.
Run with: python seed_data.py

Uses a fixed session_id so you can see it immediately by visiting
http://localhost:5000 after setting the cookie manually, OR just
start the app and the seed tasks will live under session 'seed-session-001'.
"""
import sys
import os

# Make sure we can import from the project root
sys.path.insert(0, os.path.dirname(__file__))

from app import app
from models import db, Task, AppState

SEED_SESSION = "seed-session-001"

SEED_TASKS = [
    # High priority (5)
    {"task_name": "Write project proposal",       "days_to_finish": 3, "estimated_time": "01:30", "priority": "high"},
    {"task_name": "Fix critical login bug",        "days_to_finish": 1, "estimated_time": "02:00", "priority": "high"},
    {"task_name": "Review pull requests",          "days_to_finish": 2, "estimated_time": "01:00", "priority": "high"},
    {"task_name": "Deploy hotfix to production",   "days_to_finish": 1, "estimated_time": "00:45", "priority": "high"},
    {"task_name": "Prepare investor presentation", "days_to_finish": 4, "estimated_time": "02:30", "priority": "high"},
    # Medium priority (6)
    {"task_name": "Refactor database queries",     "days_to_finish": 5, "estimated_time": "01:30", "priority": "medium"},
    {"task_name": "Write unit tests for auth",     "days_to_finish": 3, "estimated_time": "01:00", "priority": "medium"},
    {"task_name": "Update API documentation",      "days_to_finish": 4, "estimated_time": "00:45", "priority": "medium"},
    {"task_name": "Design new dashboard layout",   "days_to_finish": 5, "estimated_time": "01:15", "priority": "medium"},
    {"task_name": "Set up CI/CD pipeline",         "days_to_finish": 7, "estimated_time": "02:00", "priority": "medium"},
    {"task_name": "Conduct user interviews",       "days_to_finish": 6, "estimated_time": "00:30", "priority": "medium"},
    # Low priority (3)
    {"task_name": "Organise project files",        "days_to_finish": 7, "estimated_time": "00:30", "priority": "low"},
    {"task_name": "Update team wiki",              "days_to_finish": 7, "estimated_time": "00:45", "priority": "low"},
    {"task_name": "Archive old tickets",           "days_to_finish": 7, "estimated_time": "00:20", "priority": "low"},
]


def seed():
    with app.app_context():
        # Clear existing seed data
        Task.query.filter_by(session_id=SEED_SESSION).delete()
        AppState.query.filter_by(session_id=SEED_SESSION).delete()
        db.session.commit()

        for td in SEED_TASKS:
            hh, mm = td["estimated_time"].split(":")
            mins = int(hh) * 60 + int(mm)
            db.session.add(Task(
                session_id=SEED_SESSION,
                task_name=td["task_name"],
                days_to_finish=td["days_to_finish"],
                estimated_time=td["estimated_time"],
                estimated_mins=mins,
                priority=td["priority"],
                status="pending",
                scheduled_day=None,
            ))

        db.session.add(AppState(session_id=SEED_SESSION))
        db.session.commit()

        print(f"[OK] Seeded {len(SEED_TASKS)} tasks under session '{SEED_SESSION}'")
        print("  Open http://localhost:5000 and set cookie scheduler_session=seed-session-001")
        print("  Then visit /schedule to generate the schedule.")


if __name__ == "__main__":
    seed()
