from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timezone

db = SQLAlchemy()


class User(UserMixin, db.Model):
    __tablename__ = 'users'

    id            = db.Column(db.Integer, primary_key=True)
    email         = db.Column(db.Text, nullable=False, unique=True, index=True)
    password_hash = db.Column(db.Text, nullable=False)
    created_at    = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def set_password(self, password: str):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)


class Task(db.Model):
    __tablename__ = 'tasks'

    id             = db.Column(db.Integer, primary_key=True)
    session_id     = db.Column(db.Text, nullable=False, index=True)
    task_name      = db.Column(db.Text, nullable=False)
    days_to_finish = db.Column(db.Integer, nullable=False)
    estimated_time = db.Column(db.Text, nullable=False)   # stored as "HH:MM"
    estimated_mins = db.Column(db.Integer, nullable=False) # HH*60 + MM
    priority       = db.Column(db.Text, nullable=False)    # 'high' | 'medium' | 'low'
    status         = db.Column(db.Text, nullable=False, default='pending')  # 'pending' | 'completed'
    repeat_days    = db.Column(db.Integer, nullable=True)                   # null = no repeat, N = repeat every N days
    scheduled_day  = db.Column(db.Integer, nullable=True)  # 1-based day number
    batch_id       = db.Column(db.Integer, nullable=False, default=1, server_default='1')  # groups tasks by list generation
    created_at     = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            'id': self.id,
            'task_name': self.task_name,
            'days_to_finish': self.days_to_finish,
            'estimated_time': self.estimated_time,
            'estimated_mins': self.estimated_mins,
            'priority': self.priority,
            'status': self.status,
            'scheduled_day': self.scheduled_day,
            'repeat_days': self.repeat_days,
        }


class AppState(db.Model):
    __tablename__ = 'app_state'

    id                      = db.Column(db.Integer, primary_key=True)
    session_id              = db.Column(db.Text, nullable=False, unique=True, index=True)
    current_day             = db.Column(db.Integer, nullable=False, default=1)
    total_days              = db.Column(db.Integer, nullable=True)
    schedule_generated      = db.Column(db.Boolean, nullable=False, default=False)
    last_completed_task_id  = db.Column(db.Integer, db.ForeignKey('tasks.id'), nullable=True)
    streak                  = db.Column(db.Integer, nullable=False, default=0, server_default='0')
    longest_streak          = db.Column(db.Integer, nullable=False, default=0, server_default='0')
    total_xp                = db.Column(db.Integer, nullable=False, default=0, server_default='0')
    last_activity_date      = db.Column(db.Date, nullable=True)
