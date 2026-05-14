import os

from flask import Flask, g, request
from dotenv import load_dotenv
from sqlalchemy import text, inspect as sa_inspect

load_dotenv()


def _migrate_db(app):
    """Add new columns to app_state without losing existing data."""
    new_cols = [
        ('streak',             'INTEGER NOT NULL DEFAULT 0'),
        ('longest_streak',     'INTEGER NOT NULL DEFAULT 0'),
        ('total_xp',           'INTEGER NOT NULL DEFAULT 0'),
        ('last_activity_date', 'TEXT'),
    ]
    from models import db
    inspector = sa_inspect(db.engine)
    if 'app_state' not in inspector.get_table_names():
        return
    existing = {col['name'] for col in inspector.get_columns('app_state')}
    with db.engine.connect() as conn:
        for col_name, col_def in new_cols:
            if col_name not in existing:
                conn.execute(text(f'ALTER TABLE app_state ADD COLUMN {col_name} {col_def}'))
        conn.commit()


def create_app():
    app = Flask(__name__)

    # ── Database URI ──────────────────────────────────────────────────────────
    uri = os.environ.get("DATABASE_URL", "sqlite:///scheduler.db")
    if uri.startswith("postgres://"):
        uri = uri.replace("postgres://", "postgresql://", 1)

    app.config["SQLALCHEMY_DATABASE_URI"] = uri
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-change-in-prod")

    # ── Mail config ───────────────────────────────────────────────────────────
    app.config["MAIL_SERVER"]         = os.environ.get("MAIL_SERVER", "smtp.gmail.com")
    app.config["MAIL_PORT"]           = int(os.environ.get("MAIL_PORT", 587))
    app.config["MAIL_USE_TLS"]        = os.environ.get("MAIL_USE_TLS", "true").lower() == "true"
    app.config["MAIL_USERNAME"]       = os.environ.get("MAIL_USERNAME", "")
    app.config["MAIL_PASSWORD"]       = os.environ.get("MAIL_PASSWORD", "")
    app.config["MAIL_DEFAULT_SENDER"] = os.environ.get("MAIL_DEFAULT_SENDER", "noreply@todolist.app")

    # ── Init extensions ───────────────────────────────────────────────────────
    from models import db, User
    from extensions import login_manager, mail

    db.init_app(app)
    login_manager.init_app(app)
    mail.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))

    with app.app_context():
        db.create_all()
        _migrate_db(app)

    # ── Session key ───────────────────────────────────────────────────────────
    @app.before_request
    def load_session():
        """Set g.session_id to the authenticated user's key."""
        from flask_login import current_user
        if current_user.is_authenticated:
            g.session_id = f"user:{current_user.id}"
        else:
            g.session_id = None

    # ── Context processor — undo button state + auth state for all templates ──
    @app.context_processor
    def inject_globals():
        from flask_login import current_user
        session_id   = g.get("session_id")
        undo_enabled = False
        if session_id:
            from models import AppState
            state = AppState.query.filter_by(session_id=session_id).first()
            undo_enabled = bool(state and state.last_completed_task_id)
        return {
            "undo_enabled":   undo_enabled,
            "current_user":   current_user,
        }

    # ── Register blueprints ───────────────────────────────────────────────────
    from routes import main_bp
    from auth import auth_bp
    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)

    return app


# Top-level instance used by gunicorn and `python app.py`
app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
