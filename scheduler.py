import math
from models import db, Task, AppState


def _assign_tasks_to_days(tasks: list, num_days: int, start_day: int = 1) -> dict:
    """
    Core distribution logic. Assigns task.scheduled_day but does NOT commit.
    Returns {actual_day: [Task]}.

    Rules:
    - tasks_per_day = floor(total / num_days); remainder goes to last day
    - Each day gets exactly 1 High-priority task if available
    - Remaining slots filled: Medium first, then Low, then overflow High
    """
    if not tasks or num_days <= 0:
        return {}

    num_days = max(1, num_days)
    total = len(tasks)
    tasks_per_day = math.floor(total / num_days)
    remainder = total % num_days

    high   = [t for t in tasks if t.priority == 'high']
    medium = [t for t in tasks if t.priority == 'medium']
    low    = [t for t in tasks if t.priority == 'low']

    schedule = {}

    for i in range(1, num_days + 1):
        actual_day = start_day + i - 1
        is_last = (i == num_days)
        slots = tasks_per_day + (remainder if is_last else 0)
        day_tasks = []

        # Assign 1 High per day first
        if high:
            day_tasks.append(high.pop(0))

        # Fill remaining slots: Medium → Low → overflow High
        while len(day_tasks) < slots:
            if medium:
                day_tasks.append(medium.pop(0))
            elif low:
                day_tasks.append(low.pop(0))
            elif high:
                day_tasks.append(high.pop(0))
            else:
                break

        schedule[actual_day] = day_tasks

    # Attach any leftover tasks to the first day (more High tasks than days)
    leftover = high + medium + low
    if leftover:
        schedule.setdefault(start_day, []).extend(leftover)

    # Persist scheduled_day on task objects (caller must commit)
    for day, day_tasks in schedule.items():
        for task in day_tasks:
            task.scheduled_day = day

    return schedule


def distribute_tasks(tasks: list, num_days: int) -> dict:
    """
    Initial schedule generation starting from day 1.
    Assigns scheduled_day on each Task and commits.
    Returns {day_number: [Task]}.
    """
    schedule = _assign_tasks_to_days(tasks, num_days, start_day=1)
    db.session.commit()
    return schedule


def recalculate_schedule(pending_tasks: list, current_day: int, days_remaining: int) -> dict:
    """
    Re-distributes pending_tasks across days_remaining days starting from current_day.
    Only affects tasks with scheduled_day >= current_day.
    Persists scheduled_day on each task and commits.
    Returns {day_number: [Task]}.
    """
    if not pending_tasks:
        db.session.commit()
        return {}

    days_remaining = max(1, days_remaining)

    # Reset scheduled_day before reassigning
    for task in pending_tasks:
        task.scheduled_day = None

    schedule = _assign_tasks_to_days(pending_tasks, days_remaining, start_day=current_day)
    db.session.commit()
    return schedule


def get_todays_tasks(current_day: int, session_id: str) -> list:
    """Returns all pending tasks for current_day scoped to the session."""
    return Task.query.filter_by(
        session_id=session_id,
        scheduled_day=current_day,
        status='pending'
    ).order_by(Task.priority).all()


def advance_day(state: AppState) -> int:
    """Increments AppState.current_day and commits. Returns new day number."""
    state.current_day += 1
    db.session.commit()
    return state.current_day


def get_estimated_minutes_remaining(current_day: int, session_id: str) -> int:
    """Returns SUM(estimated_mins) for all pending tasks on current_day. Returns 0 if none."""
    tasks = Task.query.filter_by(
        session_id=session_id,
        scheduled_day=current_day,
        status='pending'
    ).all()
    return sum(t.estimated_mins for t in tasks)
