import re
from collections import defaultdict
from datetime import date as date_type
from flask import (
    Blueprint, g, jsonify, redirect, render_template,
    request, url_for, flash
)
from flask_login import current_user
from models import db, Task, AppState
from scheduler import (
    distribute_tasks, recalculate_schedule,
    get_todays_tasks, advance_day, get_estimated_minutes_remaining
)

main_bp = Blueprint("main", __name__)

# ── XP / Streak / Level ───────────────────────────────────────────────────────

_XP_BY_PRIORITY = {'high': 15, 'medium': 10, 'low': 5}
_XP_PER_LEVEL   = 100
_LEVEL_NAMES    = {
    1: 'Recruit', 2: 'Operative', 3: 'Warrior',
    4: 'Champion', 5: 'Legend',   6: 'Inferno Lord',
}


def _compute_level(total_xp: int) -> dict:
    level   = (total_xp // _XP_PER_LEVEL) + 1
    xp_in   = total_xp % _XP_PER_LEVEL
    name    = _LEVEL_NAMES.get(level, f'Mythic {level - 6}')
    return {
        'level':          level,
        'level_name':     name,
        'xp_in_level':    xp_in,
        'xp_to_next':     _XP_PER_LEVEL,
        'xp_percent_lvl': int((xp_in / _XP_PER_LEVEL) * 100),
    }


def _update_streak_and_xp(state: AppState, task) -> dict:
    today     = date_type.today()
    xp_earned = _XP_BY_PRIORITY.get(task.priority, 10)
    old_level = (getattr(state, 'total_xp', 0) // _XP_PER_LEVEL) + 1

    state.total_xp = (getattr(state, 'total_xp', 0) or 0) + xp_earned
    new_level = (state.total_xp // _XP_PER_LEVEL) + 1

    last = getattr(state, 'last_activity_date', None)
    streak = getattr(state, 'streak', 0) or 0
    if last is None:
        streak = 1
    elif last == today:
        pass  # already updated today
    elif (today - last).days == 1:
        streak += 1
    else:
        streak = 1  # missed a day — streak resets

    state.streak             = streak
    state.last_activity_date = today
    state.longest_streak     = max(getattr(state, 'longest_streak', 0) or 0, streak)

    lvl = _compute_level(state.total_xp)
    return {
        'xp_earned':      xp_earned,
        'total_xp':       state.total_xp,
        'streak':         state.streak,
        'longest_streak': state.longest_streak,
        'level_up':       new_level > old_level,
        **lvl,
    }


def _streak_template_vars(state: AppState) -> dict:
    total_xp = getattr(state, 'total_xp', 0) or 0
    lvl      = _compute_level(total_xp)
    return {
        'streak':         getattr(state, 'streak', 0) or 0,
        'longest_streak': getattr(state, 'longest_streak', 0) or 0,
        'total_xp':       total_xp,
        **lvl,
    }


@main_bp.before_request
def require_login():
    if request.endpoint == "main.health_check":
        return
    if not current_user.is_authenticated:
        flash("Please log in to access this page.", "info")
        return redirect(url_for("auth.login"))

# ── Helpers ───────────────────────────────────────────────────────────────────

TIME_RE = re.compile(r'^\d{2}:\d{2}$')


def get_or_create_state(session_id: str) -> AppState:
    """Get AppState for this session, creating it if absent."""
    state = AppState.query.filter_by(session_id=session_id).first()
    if state is None:
        state = AppState(session_id=session_id)
        db.session.add(state)
        db.session.commit()
    return state


def parse_estimated_time(value: str):
    """
    Validate 'HH:MM' string.
    Returns (estimated_mins: int, error: str|None).
    """
    if not value or not TIME_RE.match(value.strip()):
        return None, "Time must be in HH:MM format (e.g. 01:30)"
    hh, mm = value.strip().split(":")
    mins = int(hh) * 60 + int(mm)
    if mins == 0:
        return None, "Task must take at least 1 minute"
    return mins, None


def validate_task_fields(task_name, estimated_time, days_to_finish, priority):
    """Return list of (field, error_message) tuples."""
    errors = []
    if not task_name or not task_name.strip():
        errors.append(("task_name", "Task name cannot be empty"))
    mins, err = parse_estimated_time(estimated_time)
    if err:
        errors.append(("estimated_time", err))
    try:
        d = int(days_to_finish)
        if d <= 0:
            errors.append(("days_to_finish", "Days to finish must be at least 1"))
    except (TypeError, ValueError):
        errors.append(("days_to_finish", "Days to finish must be a number"))
    if priority not in ("high", "medium", "low"):
        errors.append(("priority", "Priority must be high, medium, or low"))
    return errors


def days_remaining_for(state: AppState) -> int:
    """How many days are left (including today) based on stored total_days."""
    if state.total_days is None:
        return 1
    return max(1, state.total_days - state.current_day + 1)


def format_minutes(mins: int) -> str:
    """Convert integer minutes to a human-readable '~Xh Ym' string."""
    if mins <= 0:
        return ""
    h = mins // 60
    m = mins % 60
    if h > 0 and m > 0:
        return f"~{h}h {m}m"
    if h > 0:
        return f"~{h}h"
    return f"~{m}m"


# ── Routes ────────────────────────────────────────────────────────────────────

@main_bp.route("/health")
def health_check():
    return jsonify({"status": "ok"})


@main_bp.route("/")
def home():
    session_id = g.session_id
    state = get_or_create_state(session_id)

    total_tasks     = Task.query.filter_by(session_id=session_id).count()
    completed_tasks = Task.query.filter_by(session_id=session_id, status="completed").count()
    pending_total   = total_tasks - completed_tasks

    # XP percentage
    xp_percent = int((completed_tasks / total_tasks) * 100) if total_tasks else 0

    sv = _streak_template_vars(state)

    # All done check
    if total_tasks > 0 and completed_tasks == total_tasks:
        return render_template("home.html",
                               all_done=True,
                               xp_percent=100,
                               total_tasks=total_tasks,
                               completed_tasks=completed_tasks,
                               state=state, **sv)

    if not state.schedule_generated:
        return render_template("home.html",
                               no_schedule=True,
                               total_tasks=total_tasks,
                               pending_total=pending_total,
                               xp_percent=xp_percent,
                               state=state, **sv)

    today_tasks       = get_todays_tasks(state.current_day, session_id)
    mins_remaining    = get_estimated_minutes_remaining(state.current_day, session_id)
    time_label        = format_minutes(mins_remaining)

    return render_template("home.html",
                           state=state,
                           today_tasks=today_tasks,
                           total_tasks=total_tasks,
                           completed_tasks=completed_tasks,
                           pending_total=pending_total,
                           xp_percent=xp_percent,
                           mins_remaining=mins_remaining,
                           time_label=time_label,
                           no_schedule=False,
                           all_done=False,
                           **sv)


@main_bp.route("/create", methods=["GET", "POST"])
def create_task():
    session_id = g.session_id
    state      = get_or_create_state(session_id)

    if request.method == "GET":
        return render_template("create.html",
                               schedule_generated=state.schedule_generated)

    # ── POST: bulk task creation ──────────────────────────────────────────────
    names            = request.form.getlist("task_name[]")
    times            = request.form.getlist("estimated_time[]")
    priorities       = request.form.getlist("priority[]")
    days_list        = request.form.getlist("days_to_finish[]")
    repeat_days_list = request.form.getlist("repeat_days[]")

    if not names:
        flash("Please add at least one task.", "error")
        return render_template("create.html",
                               schedule_generated=state.schedule_generated)

    all_errors = []
    valid_tasks = []

    for i, (name, etime, prio, days) in enumerate(zip(names, times, priorities, days_list)):
        errs = validate_task_fields(name, etime, days, prio)
        if errs:
            all_errors.append((i, errs))
        else:
            mins, _ = parse_estimated_time(etime)
            raw_repeat = repeat_days_list[i] if i < len(repeat_days_list) else ""
            try:
                repeat_days = int(raw_repeat) if raw_repeat.strip() else None
                if repeat_days is not None and repeat_days < 1:
                    repeat_days = None
            except (ValueError, AttributeError):
                repeat_days = None
            valid_tasks.append({
                "task_name": name.strip(),
                "estimated_time": etime.strip(),
                "estimated_mins": mins,
                "priority": prio,
                "days_to_finish": int(days),
                "repeat_days": repeat_days,
            })

    if all_errors:
        # Return errors as JSON for client-side shake animation
        return jsonify({
            "success": False,
            "errors": [
                {"row": i, "field": f, "message": m}
                for i, row_errs in all_errors
                for f, m in row_errs
            ]
        }), 400

    # Save tasks
    for td in valid_tasks:
        db.session.add(Task(session_id=session_id, **td))
    db.session.commit()

    # If schedule already generated, flag it needs regeneration
    if state.schedule_generated:
        state.schedule_generated = False
        state.total_days = None
        # Clear scheduled_day on all pending tasks so they don't show on home
        Task.query.filter_by(session_id=session_id, status="pending").update(
            {"scheduled_day": None}
        )
        db.session.commit()

    return jsonify({"success": True, "count": len(valid_tasks)})


@main_bp.route("/schedule", methods=["GET", "POST"])
def generate_schedule():
    session_id = g.session_id
    state      = get_or_create_state(session_id)

    pending_tasks = Task.query.filter_by(
        session_id=session_id, status="pending"
    ).all()

    if not pending_tasks:
        flash("Add some tasks first!", "info")
        return redirect(url_for("main.create_task"))

    if request.method == "GET":
        if state.schedule_generated:
            total     = Task.query.filter_by(session_id=session_id).count()
            completed = Task.query.filter_by(session_id=session_id, status="completed").count()
            all_done  = (total > 0 and total == completed)

            if all_done:
                return render_template("schedule.html",
                                       schedule_generated=True,
                                       all_done=True,
                                       by_day={},
                                       state=state,
                                       total_days=state.total_days)

            # Show only pending tasks grouped by day
            pending_tasks = Task.query.filter_by(
                session_id=session_id, status="pending"
            ).order_by(Task.scheduled_day, Task.priority).all()
            by_day = {}
            for t in pending_tasks:
                day = t.scheduled_day or 0
                by_day.setdefault(day, []).append(t)
            return render_template("schedule.html",
                                   schedule_generated=True,
                                   all_done=False,
                                   by_day=by_day,
                                   state=state,
                                   total_days=state.total_days)
        return render_template("schedule.html",
                               schedule_generated=False,
                               all_done=False,
                               state=state)

    # ── POST: generate schedule ───────────────────────────────────────────────
    # Use max(days_to_finish) as the planning horizon so tasks spread across
    # the full available window. The most urgent tasks (high priority) are
    # still scheduled first each day.
    num_days = max(t.days_to_finish for t in pending_tasks)
    distribute_tasks(pending_tasks, num_days)

    state.total_days         = num_days
    state.schedule_generated = True
    state.current_day        = 1
    db.session.commit()

    return redirect(url_for("main.generate_schedule"))


@main_bp.route("/start-schedule", methods=["POST"])
def start_schedule():
    """Sets current_day = 1 and redirects home (used after viewing generated schedule)."""
    session_id = g.session_id
    state      = get_or_create_state(session_id)
    state.current_day = 1
    db.session.commit()
    return redirect(url_for("main.home"))


@main_bp.route("/complete/<int:task_id>", methods=["POST"])
def complete_task(task_id):
    session_id = g.session_id
    state      = get_or_create_state(session_id)

    task = Task.query.filter_by(id=task_id, session_id=session_id).first()
    if not task:
        return jsonify({"error": "Task not found"}), 404

    # Idempotent: already completed
    if task.status == "completed":
        return jsonify({"day_complete": False})

    # Mark complete and record for single-level undo
    task.status = "completed"
    state.last_completed_task_id = task_id

    # Update streak + XP before committing
    xp_data = _update_streak_and_xp(state, task)
    db.session.commit()

    # Check global completion
    total     = Task.query.filter_by(session_id=session_id).count()
    completed = Task.query.filter_by(session_id=session_id, status="completed").count()
    if total > 0 and total == completed:
        return jsonify({"all_done": True, **xp_data})

    # Check if current day is now empty
    current_day_pending = Task.query.filter_by(
        session_id=session_id,
        scheduled_day=state.current_day,
        status="pending"
    ).count()

    if current_day_pending == 0:
        # Advance day
        new_day = advance_day(state)
        remaining_pending = Task.query.filter(
            Task.session_id == session_id,
            Task.status == "pending",
        ).all()
        dr = days_remaining_for(state)
        if remaining_pending and dr > 0:
            recalculate_schedule(remaining_pending, new_day, dr)
        return jsonify({"day_complete": True, "next_day": new_day, **xp_data})

    # Recalculate for current and future days
    pending_to_recalc = Task.query.filter(
        Task.session_id == session_id,
        Task.status == "pending",
        Task.scheduled_day >= state.current_day,
    ).all()
    dr = days_remaining_for(state)
    if pending_to_recalc and dr > 0:
        recalculate_schedule(pending_to_recalc, state.current_day, dr)

    mins = get_estimated_minutes_remaining(state.current_day, session_id)
    return jsonify({
        "day_complete": False,
        "estimated_mins_remaining": mins,
        "time_label": format_minutes(mins),
        **xp_data,
    })


@main_bp.route("/undo", methods=["POST"])
def undo_completion():
    session_id = g.session_id
    state      = get_or_create_state(session_id)

    if not state.last_completed_task_id:
        return jsonify({"error": "Nothing to undo"}), 400

    task = Task.query.filter_by(
        id=state.last_completed_task_id,
        session_id=session_id
    ).first()
    if not task:
        state.last_completed_task_id = None
        db.session.commit()
        return jsonify({"error": "Task not found"}), 404

    # Restore to pending
    task.status = "pending"

    # If the task's day has already passed, surface it today
    if task.scheduled_day is None or task.scheduled_day < state.current_day:
        task.scheduled_day = state.current_day

    state.last_completed_task_id = None
    db.session.commit()

    # Recalculate
    pending = Task.query.filter(
        Task.session_id == session_id,
        Task.status == "pending",
    ).all()
    dr = days_remaining_for(state)
    if pending and dr > 0:
        recalculate_schedule(pending, state.current_day, dr)

    mins = get_estimated_minutes_remaining(state.current_day, session_id)
    return jsonify({
        "success": True,
        "task": task.to_dict(),
        "time_label": format_minutes(mins),
    })


@main_bp.route("/edit/<int:task_id>", methods=["PUT"])
def edit_task(task_id):
    session_id = g.session_id
    state      = get_or_create_state(session_id)

    task = Task.query.filter_by(id=task_id, session_id=session_id).first()
    if not task:
        return jsonify({"error": "Task not found"}), 404
    if task.status == "completed":
        return jsonify({"error": "Cannot edit a completed task"}), 403

    data = request.get_json() or {}
    task_name      = data.get("task_name", "").strip()
    estimated_time = data.get("estimated_time", "").strip()
    priority       = data.get("priority", "").strip().lower()

    errs = validate_task_fields(task_name, estimated_time, task.days_to_finish, priority)
    if errs:
        return jsonify({"errors": [{"field": f, "message": m} for f, m in errs]}), 400

    mins, _ = parse_estimated_time(estimated_time)
    priority_changed = (task.priority != priority)

    task.task_name      = task_name
    task.estimated_time = estimated_time
    task.estimated_mins = mins
    task.priority       = priority
    db.session.commit()

    rescheduled = []
    if priority_changed:
        pending = Task.query.filter(
            Task.session_id == session_id,
            Task.status == "pending",
        ).all()
        dr = days_remaining_for(state)
        if pending and dr > 0:
            recalculate_schedule(pending, state.current_day, dr)
        # Build rescheduled list for frontend
        for t in pending:
            rescheduled.append({"id": t.id, "scheduled_day": t.scheduled_day})

    return jsonify({
        "success": True,
        "task": task.to_dict(),
        "rescheduled": rescheduled,
    })


@main_bp.route("/update")
def update_tasks():
    session_id = g.session_id
    state      = get_or_create_state(session_id)

    pending_tasks = Task.query.filter_by(session_id=session_id, status="pending")\
        .order_by(Task.scheduled_day.nullslast(), Task.priority).all()

    # Group by day for display; unscheduled go under day 0
    by_day = {}
    for t in pending_tasks:
        day = t.scheduled_day if t.scheduled_day is not None else 0
        by_day.setdefault(day, []).append(t)

    return render_template("update.html",
                           by_day=by_day,
                           state=state,
                           all_tasks=pending_tasks)


@main_bp.route("/next-day", methods=["POST"])
def next_day():
    """Emergency manual day advance."""
    session_id = g.session_id
    state      = get_or_create_state(session_id)
    new_day    = advance_day(state)
    pending    = Task.query.filter(
        Task.session_id == session_id,
        Task.status == "pending",
    ).all()
    dr = days_remaining_for(state)
    if pending and dr > 0:
        recalculate_schedule(pending, new_day, dr)
    return redirect(url_for("main.home"))


@main_bp.route("/history")
def history():
    session_id = g.session_id
    state      = get_or_create_state(session_id)

    completed_tasks = Task.query.filter_by(
        session_id=session_id, status="completed"
    ).order_by(Task.created_at.desc(), Task.priority).all()

    # Group by the date the task was created (i.e. the batch submission date)
    by_date = defaultdict(list)
    for t in completed_tasks:
        date_key = t.created_at.date() if t.created_at else None
        by_date[date_key].append(t)

    # Sorted descending (most recent first)
    sorted_dates = sorted(
        by_date.keys(),
        key=lambda d: d.toordinal() if d else 0,
        reverse=True,
    )

    return render_template("history.html",
                           by_date=by_date,
                           sorted_dates=sorted_dates,
                           completed_tasks=completed_tasks,
                           state=state)


@main_bp.route("/history/clear", methods=["POST"])
def clear_history():
    """Delete all completed tasks for the current session."""
    session_id = g.session_id
    Task.query.filter_by(session_id=session_id, status="completed").delete()
    db.session.commit()
    flash("Completed task history cleared.", "info")
    return redirect(url_for("main.history"))


@main_bp.route("/free-time")
def free_time():
    session_id = g.session_id
    state = get_or_create_state(session_id)

    free_time_input = request.args.get("free_time", "").strip()
    matching_tasks = []
    free_mins = None
    error = None

    if free_time_input:
        free_mins, err = parse_estimated_time(free_time_input)
        if err:
            error = err
        else:
            tasks = Task.query.filter(
                Task.session_id == session_id,
                Task.status == "pending",
                Task.estimated_mins <= free_mins,
            ).all()
            priority_order = {"high": 0, "medium": 1, "low": 2}
            matching_tasks = sorted(
                tasks,
                key=lambda t: (priority_order.get(t.priority, 3), t.estimated_mins),
            )

    return render_template(
        "free_time.html",
        state=state,
        matching_tasks=matching_tasks,
        free_mins=free_mins,
        free_time_input=free_time_input,
        total_used=sum(t.estimated_mins for t in matching_tasks),
        error=error,
    )


@main_bp.route("/reset", methods=["POST"])
def reset_session():
    """Delete all data for the current session."""
    session_id = g.session_id
    Task.query.filter_by(session_id=session_id).delete()
    state = AppState.query.filter_by(session_id=session_id).first()
    if state:
        state.streak = 0
        state.longest_streak = 0
        state.total_xp = 0
        state.last_activity_date = None
        state.schedule_generated = False
        state.current_day = 1
        state.total_days = None
        state.last_completed_task_id = None
    db.session.commit()
    flash("All data has been reset.", "info")
    return redirect(url_for("main.home"))
