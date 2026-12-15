from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)

from .db import get_db
from .services import (
    is_http_url,
    now_utc,
    refresh_search_text,
    touch_collection,
    unique_slug,
)
from .utils import VERDICT_LABELS, admin_required

bp = Blueprint("admin", __name__, url_prefix="/admin")


def read_collection_form():
    return {
        "title": request.form.get("title", "").strip(),
        "category_id": request.form.get("category_id", "").strip(),
        "summary": request.form.get("summary", "").strip(),
        "intro": request.form.get("intro", "").strip(),
        "need_to_know": request.form.get("need_to_know", "").strip(),
        "marketing_note": request.form.get("marketing_note", "").strip(),
        "featured": "1" if request.form.get("featured") else "",
        "published": "1" if request.form.get("published") else "",
    }


def validate_collection_form(db, form):
    errors = {}
    title = form["title"]
    summary = form["summary"]
    intro = form["intro"]
    need_to_know = form["need_to_know"]
    marketing_note = form["marketing_note"]

    if len(title) < 5 or len(title) > 140:
        errors["title"] = "Заголовок должен быть от 5 до 140 символов."
    if len(summary) < 20 or len(summary) > 300:
        errors["summary"] = "Краткое описание должно быть от 20 до 300 символов."
    if len(intro) < 40 or len(intro) > 4000:
        errors["intro"] = "Вводный текст должен быть от 40 до 4000 символов."
    if len(need_to_know) < 20 or len(need_to_know) > 3000:
        errors["need_to_know"] = "Список «Что реально нужно» должен быть от 20 до 3000 символов."
    if len(marketing_note) < 20 or len(marketing_note) > 3000:
        errors["marketing_note"] = "Текст «Что продают» должен быть от 20 до 3000 символов."

    category_id = None
    if form["category_id"].isdigit():
        category = db.execute(
            "SELECT id FROM categories WHERE id = ?",
            (int(form["category_id"]),),
        ).fetchone()
        if category is not None:
            category_id = category["id"]
    if category_id is None:
        errors["category_id"] = "Выберите тему подборки."

    data = {
        "title": title,
        "category_id": category_id,
        "summary": summary,
        "intro": intro,
        "need_to_know": need_to_know,
        "marketing_note": marketing_note,
        "featured": 1 if form["featured"] else 0,
        "published": 1 if form["published"] else 0,
    }
    return data, errors


def read_tool_form():
    return {
        "name": request.form.get("name", "").strip(),
        "url": request.form.get("url", "").strip(),
        "verdict": request.form.get("verdict", "enough").strip(),
        "note": request.form.get("note", "").strip(),
        "position": request.form.get("position", "1").strip(),
    }


def validate_tool_form(form):
    errors = {}
    if len(form["name"]) < 2 or len(form["name"]) > 100:
        errors["name"] = "Название должно быть от 2 до 100 символов."
    if len(form["url"]) > 500 or not is_http_url(form["url"]):
        errors["url"] = "Укажите полную ссылку, которая начинается с http:// или https://."
    if form["verdict"] not in VERDICT_LABELS:
        errors["verdict"] = "Выберите вердикт из списка."
    if len(form["note"]) < 10 or len(form["note"]) > 600:
        errors["note"] = "Комментарий должен быть от 10 до 600 символов."
    position = None
    if form["position"].isdigit():
        position = int(form["position"])
        if position < 1 or position > 99:
            position = None
    if position is None:
        errors["position"] = "Порядковый номер должен быть целым числом от 1 до 99."

    data = {
        "name": form["name"],
        "url": form["url"],
        "verdict": form["verdict"],
        "note": form["note"],
        "position": position,
    }
    return data, errors


def read_source_form():
    return {
        "title": request.form.get("title", "").strip(),
        "publisher": request.form.get("publisher", "").strip(),
        "url": request.form.get("url", "").strip(),
    }


def validate_source_form(form):
    errors = {}
    if len(form["title"]) < 4 or len(form["title"]) > 200:
        errors["title"] = "Название источника должно быть от 4 до 200 символов."
    if len(form["publisher"]) < 2 or len(form["publisher"]) > 80:
        errors["publisher"] = "Укажите издателя или компанию."
    if len(form["url"]) > 500 or not is_http_url(form["url"]):
        errors["url"] = "Укажите полную ссылку, которая начинается с http:// или https://."
    return {
        "title": form["title"],
        "publisher": form["publisher"],
        "url": form["url"],
    }, errors


@bp.route("/")
@admin_required
def dashboard():
    db = get_db()
    stats = db.execute(
        """
        SELECT
            (SELECT COUNT(*) FROM collections) AS collections,
            (SELECT COUNT(*) FROM collections WHERE published = 1) AS published,
            (SELECT COUNT(*) FROM tools) AS tools,
            (SELECT COUNT(*) FROM reviews) AS reviews,
            (SELECT COUNT(*) FROM users) AS users,
            (SELECT COALESCE(ROUND(AVG(rating), 1), 0) FROM reviews) AS average_rating
        """
    ).fetchone()
    collections = db.execute(
        """
        SELECT c.id, c.slug, c.title, c.published, c.featured, c.updated_at,
               cat.name AS category_name,
               (SELECT COUNT(*) FROM tools t WHERE t.collection_id = c.id) AS tool_count,
               (SELECT COUNT(*) FROM reviews r WHERE r.collection_id = c.id) AS review_count,
               (SELECT COALESCE(ROUND(AVG(r.rating), 1), 0) FROM reviews r
                WHERE r.collection_id = c.id) AS rating
        FROM collections c
        JOIN categories cat ON cat.id = c.category_id
        ORDER BY c.updated_at DESC, c.title ASC
        """
    ).fetchall()
    recent_reviews = db.execute(
        """
        SELECT r.id, r.rating, r.body, r.created_at, u.name AS user_name,
               c.title, c.slug
        FROM reviews r
        JOIN users u ON u.id = r.user_id
        JOIN collections c ON c.id = r.collection_id
        ORDER BY r.created_at DESC, r.id DESC
        LIMIT 5
        """
    ).fetchall()
    return render_template(
        "admin/dashboard.html",
        stats=stats,
        collections=collections,
        recent_reviews=recent_reviews,
    )


@bp.route("/reviews")
@admin_required
def reviews():
    db = get_db()
    rows = db.execute(
        """
        SELECT r.id, r.rating, r.body, r.created_at, r.updated_at,
               u.name AS user_name, u.email, c.title, c.slug
        FROM reviews r
        JOIN users u ON u.id = r.user_id
        JOIN collections c ON c.id = r.collection_id
        ORDER BY r.created_at DESC, r.id DESC
        """
    ).fetchall()
    return render_template("admin/reviews.html", reviews=rows)


@bp.route("/collections/new", methods=("GET", "POST"))
@admin_required
def collection_create():
    db = get_db()
    categories = db.execute("SELECT * FROM categories ORDER BY id").fetchall()
    errors = {}
    form = {
        "title": "",
        "category_id": "",
        "summary": "",
        "intro": "",
        "need_to_know": "",
        "marketing_note": "",
        "featured": "",
        "published": "1",
    }

    if request.method == "POST":
        form = read_collection_form()
        data, errors = validate_collection_form(db, form)
        if not errors:
            slug = unique_slug(db, data["title"])
            timestamp = now_utc()
            cursor = db.execute(
                """
                INSERT INTO collections (
                    slug, title, category_id, summary, intro, need_to_know,
                    marketing_note, featured, published, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    slug,
                    data["title"],
                    data["category_id"],
                    data["summary"],
                    data["intro"],
                    data["need_to_know"],
                    data["marketing_note"],
                    data["featured"],
                    data["published"],
                    timestamp,
                    timestamp,
                ),
            )
            refresh_search_text(db, cursor.lastrowid)
            db.commit()
            flash("Подборка создана. Добавьте инструменты и источники.", "success")
            return redirect(url_for("admin.collection_edit", collection_id=cursor.lastrowid))

    return render_template(
        "admin/collection_form.html",
        form=form,
        errors=errors,
        categories=categories,
        collection=None,
    )


@bp.route("/collections/<int:collection_id>/edit", methods=("GET", "POST"))
@admin_required
def collection_edit(collection_id):
    db = get_db()
    collection = db.execute(
        "SELECT * FROM collections WHERE id = ?",
        (collection_id,),
    ).fetchone()
    if collection is None:
        abort(404)
    categories = db.execute("SELECT * FROM categories ORDER BY id").fetchall()
    errors = {}
    form = {
        "title": collection["title"],
        "category_id": str(collection["category_id"]),
        "summary": collection["summary"],
        "intro": collection["intro"],
        "need_to_know": collection["need_to_know"],
        "marketing_note": collection["marketing_note"],
        "featured": "1" if collection["featured"] else "",
        "published": "1" if collection["published"] else "",
    }

    if request.method == "POST":
        form = read_collection_form()
        data, errors = validate_collection_form(db, form)
        if not errors:
            db.execute(
                """
                UPDATE collections
                SET title = ?, category_id = ?, summary = ?, intro = ?,
                    need_to_know = ?, marketing_note = ?, featured = ?,
                    published = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    data["title"],
                    data["category_id"],
                    data["summary"],
                    data["intro"],
                    data["need_to_know"],
                    data["marketing_note"],
                    data["featured"],
                    data["published"],
                    now_utc(),
                    collection_id,
                ),
            )
            refresh_search_text(db, collection_id)
            db.commit()
            flash("Подборка сохранена.", "success")
            return redirect(url_for("admin.collection_edit", collection_id=collection_id))

    tools = db.execute(
        "SELECT * FROM tools WHERE collection_id = ? ORDER BY position, id",
        (collection_id,),
    ).fetchall()
    sources = db.execute(
        "SELECT * FROM sources WHERE collection_id = ? ORDER BY id",
        (collection_id,),
    ).fetchall()
    return render_template(
        "admin/collection_form.html",
        form=form,
        errors=errors,
        categories=categories,
        collection=collection,
        tools=tools,
        sources=sources,
    )


@bp.route("/collections/<int:collection_id>/delete", methods=("POST",))
@admin_required
def collection_delete(collection_id):
    db = get_db()
    collection = db.execute(
        "SELECT id FROM collections WHERE id = ?",
        (collection_id,),
    ).fetchone()
    if collection is None:
        abort(404)
    db.execute("DELETE FROM collections WHERE id = ?", (collection_id,))
    db.commit()
    flash("Подборка удалена вместе с инструментами, источниками и отзывами.", "info")
    return redirect(url_for("admin.dashboard"))


@bp.route("/collections/<int:collection_id>/tools/new", methods=("GET", "POST"))
@admin_required
def tool_create(collection_id):
    db = get_db()
    collection = db.execute(
        "SELECT id, title FROM collections WHERE id = ?",
        (collection_id,),
    ).fetchone()
    if collection is None:
        abort(404)
    errors = {}
    next_position = db.execute(
        "SELECT COALESCE(MAX(position), 0) + 1 AS value FROM tools WHERE collection_id = ?",
        (collection_id,),
    ).fetchone()["value"]
    form = {
        "name": "",
        "url": "",
        "verdict": "enough",
        "note": "",
        "position": str(next_position),
    }

    if request.method == "POST":
        form = read_tool_form()
        data, errors = validate_tool_form(form)
        if not errors:
            db.execute(
                """
                INSERT INTO tools (collection_id, name, url, verdict, note, position)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    collection_id,
                    data["name"],
                    data["url"],
                    data["verdict"],
                    data["note"],
                    data["position"],
                ),
            )
            refresh_search_text(db, collection_id)
            touch_collection(db, collection_id)
            db.commit()
            flash("Инструмент добавлен.", "success")
            return redirect(url_for("admin.collection_edit", collection_id=collection_id))

    return render_template(
        "admin/tool_form.html",
        form=form,
        errors=errors,
        collection=collection,
        tool=None,
    )


@bp.route("/tools/<int:tool_id>/edit", methods=("GET", "POST"))
@admin_required
def tool_edit(tool_id):
    db = get_db()
    tool = db.execute(
        """
        SELECT t.*, c.title AS collection_title
        FROM tools t
        JOIN collections c ON c.id = t.collection_id
        WHERE t.id = ?
        """,
        (tool_id,),
    ).fetchone()
    if tool is None:
        abort(404)
    collection = {
        "id": tool["collection_id"],
        "title": tool["collection_title"],
    }
    errors = {}
    form = {
        "name": tool["name"],
        "url": tool["url"],
        "verdict": tool["verdict"],
        "note": tool["note"],
        "position": str(tool["position"]),
    }

    if request.method == "POST":
        form = read_tool_form()
        data, errors = validate_tool_form(form)
        if not errors:
            db.execute(
                """
                UPDATE tools
                SET name = ?, url = ?, verdict = ?, note = ?, position = ?
                WHERE id = ?
                """,
                (
                    data["name"],
                    data["url"],
                    data["verdict"],
                    data["note"],
                    data["position"],
                    tool_id,
                ),
            )
            refresh_search_text(db, tool["collection_id"])
            touch_collection(db, tool["collection_id"])
            db.commit()
            flash("Инструмент сохранён.", "success")
            return redirect(url_for("admin.collection_edit", collection_id=tool["collection_id"]))

    return render_template(
        "admin/tool_form.html",
        form=form,
        errors=errors,
        collection=collection,
        tool=tool,
    )


@bp.route("/tools/<int:tool_id>/delete", methods=("POST",))
@admin_required
def tool_delete(tool_id):
    db = get_db()
    tool = db.execute(
        "SELECT id, collection_id FROM tools WHERE id = ?",
        (tool_id,),
    ).fetchone()
    if tool is None:
        abort(404)
    db.execute("DELETE FROM tools WHERE id = ?", (tool_id,))
    refresh_search_text(db, tool["collection_id"])
    touch_collection(db, tool["collection_id"])
    db.commit()
    flash("Инструмент удалён.", "info")
    return redirect(url_for("admin.collection_edit", collection_id=tool["collection_id"]))


@bp.route("/collections/<int:collection_id>/sources/new", methods=("GET", "POST"))
@admin_required
def source_create(collection_id):
    db = get_db()
    collection = db.execute(
        "SELECT id, title FROM collections WHERE id = ?",
        (collection_id,),
    ).fetchone()
    if collection is None:
        abort(404)
    errors = {}
    form = {"title": "", "publisher": "", "url": ""}

    if request.method == "POST":
        form = read_source_form()
        data, errors = validate_source_form(form)
        if not errors:
            db.execute(
                "INSERT INTO sources (collection_id, title, publisher, url) VALUES (?, ?, ?, ?)",
                (collection_id, data["title"], data["publisher"], data["url"]),
            )
            touch_collection(db, collection_id)
            db.commit()
            flash("Источник добавлен.", "success")
            return redirect(url_for("admin.collection_edit", collection_id=collection_id))

    return render_template(
        "admin/source_form.html",
        form=form,
        errors=errors,
        collection=collection,
        source=None,
    )


@bp.route("/sources/<int:source_id>/edit", methods=("GET", "POST"))
@admin_required
def source_edit(source_id):
    db = get_db()
    source = db.execute(
        """
        SELECT s.*, c.title AS collection_title
        FROM sources s
        JOIN collections c ON c.id = s.collection_id
        WHERE s.id = ?
        """,
        (source_id,),
    ).fetchone()
    if source is None:
        abort(404)
    collection = {
        "id": source["collection_id"],
        "title": source["collection_title"],
    }
    errors = {}
    form = {
        "title": source["title"],
        "publisher": source["publisher"],
        "url": source["url"],
    }

    if request.method == "POST":
        form = read_source_form()
        data, errors = validate_source_form(form)
        if not errors:
            db.execute(
                "UPDATE sources SET title = ?, publisher = ?, url = ? WHERE id = ?",
                (data["title"], data["publisher"], data["url"], source_id),
            )
            touch_collection(db, source["collection_id"])
            db.commit()
            flash("Источник сохранён.", "success")
            return redirect(url_for("admin.collection_edit", collection_id=source["collection_id"]))

    return render_template(
        "admin/source_form.html",
        form=form,
        errors=errors,
        collection=collection,
        source=source,
    )


@bp.route("/sources/<int:source_id>/delete", methods=("POST",))
@admin_required
def source_delete(source_id):
    db = get_db()
    source = db.execute(
        "SELECT id, collection_id FROM sources WHERE id = ?",
        (source_id,),
    ).fetchone()
    if source is None:
        abort(404)
    db.execute("DELETE FROM sources WHERE id = ?", (source_id,))
    touch_collection(db, source["collection_id"])
    db.commit()
    flash("Источник удалён.", "info")
    return redirect(url_for("admin.collection_edit", collection_id=source["collection_id"]))
