import re
import sqlite3

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db
from .utils import get_csrf_token, safe_next

bp = Blueprint("auth", __name__)

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def validate_email(value):
    email = value.strip().lower()
    if not email or len(email) > 120 or not EMAIL_PATTERN.match(email):
        return None
    return email


@bp.route("/register", methods=("GET", "POST"))
def register():
    next_url = safe_next(request.values.get("next")) or ""
    form = {"name": "", "email": "", "next": next_url}
    errors = {}

    if g.user is not None:
        return redirect(next_url or url_for("public.home"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = validate_email(request.form.get("email", ""))
        password = request.form.get("password", "")
        password_repeat = request.form.get("password_repeat", "")
        form = {"name": name, "email": request.form.get("email", "").strip(), "next": next_url}

        if len(name) < 2 or len(name) > 40:
            errors["name"] = "Укажите имя от 2 до 40 символов."
        if email is None:
            errors["email"] = "Проверьте адрес электронной почты."
        if len(password) < 8:
            errors["password"] = "Пароль должен быть не короче 8 символов."
        if len(password) > 128:
            errors["password"] = "Пароль слишком длинный."
        if password != password_repeat:
            errors["password_repeat"] = "Пароли не совпадают."

        if not errors:
            db = get_db()
            if db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone():
                errors["email"] = "Аккаунт с таким email уже существует."
            else:
                try:
                    cursor = db.execute(
                        "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, 'user')",
                        (name, email, generate_password_hash(password)),
                    )
                    db.commit()
                except sqlite3.IntegrityError:
                    db.rollback()
                    errors["email"] = "Аккаунт с таким email уже существует."
                else:
                    session.clear()
                    session["user_id"] = cursor.lastrowid
                    session.permanent = True
                    get_csrf_token()
                    flash("Аккаунт создан. Теперь можно оставлять отзывы и сохранять подборки.", "success")
                    return redirect(next_url or url_for("public.home"))

    return render_template("auth/register.html", form=form, errors=errors, next_url=next_url)


@bp.route("/login", methods=("GET", "POST"))
def login():
    next_url = safe_next(request.values.get("next")) or ""
    form = {"email": "", "next": next_url}
    errors = {}

    if g.user is not None:
        return redirect(next_url or url_for("public.home"))

    if request.method == "POST":
        email = validate_email(request.form.get("email", ""))
        password = request.form.get("password", "")
        form = {"email": request.form.get("email", "").strip(), "next": next_url}
        if email is None or not password:
            errors["form"] = "Введите email и пароль."
        else:
            user = get_db().execute(
                "SELECT id, password_hash FROM users WHERE email = ?",
                (email,),
            ).fetchone()
            if user is None or not check_password_hash(user["password_hash"], password):
                errors["form"] = "Неверный email или пароль."
            else:
                remember = request.form.get("remember") == "1"
                session.clear()
                session["user_id"] = user["id"]
                session.permanent = remember
                get_csrf_token()
                flash("Вы вошли в аккаунт.", "success")
                return redirect(next_url or url_for("public.home"))

    return render_template("auth/login.html", form=form, errors=errors, next_url=next_url)


@bp.route("/logout", methods=("POST",))
def logout():
    session.clear()
    flash("Вы вышли из аккаунта.", "info")
    return redirect(url_for("public.home"))
