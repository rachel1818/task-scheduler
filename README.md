# Task Scheduler

A baby-pink themed Flask web app that creates a daily task schedule based on priority, deadline, and automatically recalculates as you complete tasks.

---

## Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Start the server
python app.py

# 3. Open your browser
# http://localhost:5000
```

The SQLite database (`instance/scheduler.db`) is created automatically on first run.

---

## Seed Data (optional)

To populate 14 sample tasks for testing:

```bash
python seed_data.py
```

Then open the app, go to `/schedule`, and click **Generate Schedule** to see them in action.

---

## How It Works

### Scheduling Logic

When you click **Generate Schedule**, the app distributes all pending tasks across days using these rules:

1. `tasks_per_day = floor(total_tasks / days_to_finish)`
2. The last day absorbs any remainder tasks
3. **Exactly 1 High-priority task per day** (if available)
4. Remaining slots filled: **Medium first, then Low**
5. If High tasks run out before days end, remaining days get Medium/Low only

**Example:** 10 tasks (4H, 4M, 2L), 3-day deadline
```
Day 1: 1H + 2M  = 3 tasks
Day 2: 1H + 1M + 1L = 3 tasks
Day 3: 2H + 1M + 1L = 4 tasks  ← remainder day
```

### Dynamic Recalculation

The schedule recalculates automatically whenever you:
- Complete a task
- Undo a completion
- Edit a task's priority

### Auto Day Advance

When all tasks for the current day are marked complete, the app automatically advances to the next day — no manual button needed.

### Undo

The **↩ Undo** button in the nav restores the last completed task to pending. Only one level of undo is supported. If the completed task belonged to a day that has already passed, it's surfaced on the current day.

### Session Isolation

Each browser gets its own isolated session via a cookie (`scheduler_session`). Multiple users on the same local instance see completely separate data.

---

## Project Structure

```
task-scheduler/
├── app.py          # Flask factory, session cookie, db init
├── models.py       # Task + AppState SQLAlchemy models
├── routes.py       # All routes (Blueprint)
├── scheduler.py    # Scheduling algorithm (5 functions)
├── seed_data.py    # 14 sample tasks for testing
├── requirements.txt
├── .env            # SECRET_KEY, FLASK_ENV
├── templates/
│   ├── base.html   # Shared nav, undo button, toast
│   ├── home.html   # Day view, XP bar, auto-advance
│   ├── create.html # Bulk task creation form
│   ├── schedule.html
│   └── update.html # Manage tasks, inline edit modal
└── static/
    ├── css/main.css
    ├── css/animations.css
    ├── js/main.js
    ├── js/confetti.js
    └── js/schedule.js
```

---

## Pages

| URL | Description |
|---|---|
| `/` | Home — today's tasks, XP bar, estimated work time |
| `/create` | Add tasks (bulk, dynamic rows) |
| `/schedule` | Generate + view day-by-day schedule |
| `/update` | Manage all tasks, mark complete, edit inline |
| `/health` | `{"status": "ok"}` — health check |

---

## Deployment (Render — free tier)

1. Push to GitHub (`.env` and `*.db` are gitignored)
2. [Render](https://render.com) → New Web Service → connect repo
3. Build command: `pip install -r requirements.txt`
4. Start command: `gunicorn app:app --workers 2 --bind 0.0.0.0:$PORT`
5. Add environment variables:
   - `SECRET_KEY` → generate with `python -c "import secrets; print(secrets.token_hex(32))"`
   - `FLASK_ENV` → `production`
   - `DATABASE_URL` → Render PostgreSQL Internal URL (optional, SQLite works for low traffic)

> **Note:** Render free instances have an ephemeral disk — SQLite data resets on each redeploy. For persistence, provision a free Render PostgreSQL database and set `DATABASE_URL`. No code changes needed; the app reads from the environment variable automatically.

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `SECRET_KEY` | `dev-secret-change-in-prod` | Flask session secret |
| `FLASK_ENV` | `development` | `development` or `production` |
| `DATABASE_URL` | `sqlite:///scheduler.db` | Database URI |
