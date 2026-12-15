import os
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import Flask, abort, g, render_template, request, session

from . import db
from .utils import csrf_protect, get_csrf_token, init_app as init_utils


def load_secret_key(instance_path):
    environment_key = os.environ.get("SECRET_KEY")
    if environment_key:
        return environment_key
    path = Path(instance_path) / "secret_key"
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    key = secrets.token_hex(32)
    path.write_text(key, encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return key


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    app.config.from_mapping(
        DATABASE=str(Path(app.instance_path) / "byvanilla.sqlite"),
        AUTO_INIT=True,
        MAX_CONTENT_LENGTH=2 * 1024 * 1024,
        SESSION_COOKIE_NAME="byvanilla_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE") == "1",
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    )
    if test_config:
        app.config.update(test_config)
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = load_secret_key(app.instance_path)

    db.init_app(app)
    init_utils(app)

    from . import admin, auth, public

    app.register_blueprint(auth.bp)
    app.register_blueprint(public.bp)
    app.register_blueprint(admin.bp)

    @app.before_request
    def load_current_user():
        g.user = None
        user_id = session.get("user_id")
        if user_id is not None:
            user = db.get_db().execute(
                "SELECT id, name, email, role FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            if user is None:
                session.pop("user_id", None)
            else:
                g.user = user

    app.before_request(csrf_protect)

    @app.context_processor
    def inject_globals():
        return {
            "current_user": g.get("user"),
            "current_year": datetime.now(timezone.utc).year,
            "csrf_token": get_csrf_token,
        }

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=()",
        )
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; base-uri 'self'; form-action 'self'; "
            "frame-ancestors 'none'; object-src 'none'; img-src 'self' data:; "
            "font-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'",
        )
        if request.is_secure:
            response.headers.setdefault(
                "Strict-Transport-Security",
                "max-age=31536000; includeSubDomains",
            )
        return response

    @app.errorhandler(400)
    def bad_request(error):
        return (
            render_template(
                "errors/error.html",
                code=400,
                title="Запрос не прошёл",
                message="Форма устарела или не прошла проверку. Обновите страницу и попробуйте снова.",
            ),
            400,
        )

    @app.errorhandler(403)
    def forbidden(error):
        return (
            render_template(
                "errors/error.html",
                code=403,
                title="Доступ закрыт",
                message="У вашего аккаунта нет прав на эту страницу.",
            ),
            403,
        )

    @app.errorhandler(404)
    def not_found(error):
        return (
            render_template(
                "errors/error.html",
                code=404,
                title="Страница не найдена",
                message="Возможно, ссылка устарела или в адресе опечатка. Начните с каталога подборок.",
            ),
            404,
        )

    @app.errorhandler(500)
    def server_error(error):
        app.logger.exception("Внутренняя ошибка приложения")
        return (
            render_template(
                "errors/error.html",
                code=500,
                title="Что-то сломалось",
                message="Ошибка уже записана в журнал. Попробуйте обновить страницу или вернуться на главную.",
            ),
            500,
        )

    if app.config.get("AUTO_INIT") and not Path(app.config["DATABASE"]).exists():
        with app.app_context():
            db.init_db()

    return app
