import hmac
import secrets
from datetime import datetime
from functools import wraps
from urllib.parse import urlparse

from flask import abort, flash, g, redirect, request, session, url_for

VERDICT_LABELS = {
    "need": "Нужно",
    "enough": "Достаточно",
    "special": "Для особого случая",
    "marketing": "Маркетинг",
}

SORT_LABELS = [
    ("rating", "По оценке"),
    ("discussed", "По числу отзывов"),
    ("new", "По обновлению"),
]

MONTHS = (
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
)


def safe_next(target):
    if not target:
        return None
    if any(char in target for char in ("\r", "\n", "\\")):
        return None
    if not target.startswith("/") or target.startswith("//"):
        return None
    parsed = urlparse(target)
    if parsed.scheme or parsed.netloc:
        return None
    return target


def plural(number, one, few, many):
    number = abs(int(number))
    if number % 10 == 1 and number % 100 != 11:
        return one
    if 2 <= number % 10 <= 4 and not 12 <= number % 100 <= 14:
        return few
    return many


def ru_date(value):
    if value is None:
        return ""
    if isinstance(value, datetime):
        date = value
    else:
        text = str(value).strip()
        date = None
        for pattern in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                date = datetime.strptime(text, pattern)
                break
            except ValueError:
                continue
        if date is None:
            return text
    return f"{date.day} {MONTHS[date.month - 1]} {date.year}"


def rating_value(value):
    try:
        number = float(value or 0)
    except (TypeError, ValueError):
        number = 0.0
    return f"{number:.1f}".replace(".", ",")


def domain_text(url):
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    return host or url


def verdict_label(value):
    return VERDICT_LABELS.get(value, value)


def paragraphs(value):
    return [part.strip() for part in (value or "").split("\n\n") if part.strip()]


def lines(value):
    return [line.strip() for line in (value or "").splitlines() if line.strip()]


def get_csrf_token():
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def csrf_protect():
    if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
        return
    token = session.get("csrf_token")
    sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
    if not token or not sent or not hmac.compare_digest(str(token), str(sent)):
        abort(400)


def login_redirect():
    if request.method == "GET":
        next_url = request.full_path.rstrip("?")
        if next_url and next_url != "/":
            return redirect(url_for("auth.login", next=next_url))
    return redirect(url_for("auth.login"))


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            flash("Войдите, чтобы продолжить.", "info")
            return login_redirect()
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            flash("Войдите, чтобы открыть админку.", "info")
            return login_redirect()
        if g.user["role"] != "admin":
            abort(403)
        return view(*args, **kwargs)

    return wrapped


def catalog_url(category=None, q=None, sort=None):
    params = {}
    if q:
        params["q"] = q
    if category:
        params["category"] = category
    if sort and sort != "rating":
        params["sort"] = sort
    return url_for("public.catalog", **params)


def init_app(app):
    app.jinja_env.filters["ru_date"] = ru_date
    app.jinja_env.filters["rating_value"] = rating_value
    app.jinja_env.filters["domain_text"] = domain_text
    app.jinja_env.filters["verdict_label"] = verdict_label
    app.jinja_env.filters["paragraphs"] = paragraphs
    app.jinja_env.filters["lines"] = lines
    app.jinja_env.globals["plural"] = plural
    app.jinja_env.globals["catalog_url"] = catalog_url
    app.jinja_env.globals["VERDICT_LABELS"] = VERDICT_LABELS
    app.jinja_env.globals["csrf_token"] = get_csrf_token
