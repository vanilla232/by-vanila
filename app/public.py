from flask import (
    Blueprint,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for,
)
from .db import get_db
from .services import normalize_search, now_utc
from .utils import login_required, safe_next

bp = Blueprint("public", __name__)

CARD_SELECT = """
SELECT c.*, cat.name AS category_name, cat.slug AS category_slug, cat.color AS category_color,
       (SELECT COUNT(*) FROM tools t WHERE t.collection_id = c.id) AS tool_count,
       (SELECT COUNT(*) FROM reviews r WHERE r.collection_id = c.id) AS review_count,
       (SELECT COALESCE(ROUND(AVG(r.rating), 1), 0) FROM reviews r WHERE r.collection_id = c.id) AS rating
FROM collections c
JOIN categories cat ON cat.id = c.category_id
"""

SORT_SQL = {
    "rating": "rating DESC, review_count DESC, c.title ASC",
    "discussed": "review_count DESC, rating DESC, c.title ASC",
    "new": "c.updated_at DESC, c.title ASC",
}


def get_categories(db):
    return db.execute(
        """
        SELECT cat.id, cat.name, cat.slug, cat.color, COUNT(c.id) AS collection_count
        FROM categories cat
        LEFT JOIN collections c ON c.category_id = cat.id AND c.published = 1
        GROUP BY cat.id
        ORDER BY cat.id
        """
    ).fetchall()


def get_stats(db):
    return db.execute(
        """
        SELECT
            (SELECT COUNT(*) FROM collections WHERE published = 1) AS collections,
            (SELECT COUNT(*) FROM tools t JOIN collections c ON c.id = t.collection_id
             WHERE c.published = 1) AS tools,
            (SELECT COUNT(*) FROM reviews r JOIN collections c ON c.id = r.collection_id
             WHERE c.published = 1) AS reviews
        """
    ).fetchone()


def get_last_updated(db):
    row = db.execute(
        "SELECT MAX(updated_at) AS value FROM collections WHERE published = 1"
    ).fetchone()
    return row["value"]


def find_collection(db, slug):
    return db.execute(
        CARD_SELECT + " WHERE c.slug = ?",
        (slug,),
    ).fetchone()


def can_view(collection):
    return bool(collection["published"]) or (
        g.get("user") is not None and g.user["role"] == "admin"
    )


@bp.route("/")
def home():
    db = get_db()
    collections = db.execute(
        CARD_SELECT
        + " WHERE c.published = 1 ORDER BY c.featured DESC, c.updated_at DESC"
    ).fetchall()
    stats = get_stats(db)
    latest_reviews = db.execute(
        """
        SELECT r.body, r.rating, r.created_at, u.name AS user_name,
               c.title, c.slug, cat.name AS category_name, cat.color AS category_color
        FROM reviews r
        JOIN users u ON u.id = r.user_id
        JOIN collections c ON c.id = r.collection_id
        JOIN categories cat ON cat.id = c.category_id
        WHERE c.published = 1
        ORDER BY r.created_at DESC, r.id DESC
        LIMIT 2
        """
    ).fetchall()
    return render_template(
        "home.html",
        collections=collections,
        stats=stats,
        last_updated=get_last_updated(db),
        latest_reviews=latest_reviews,
    )


@bp.route("/collections")
def catalog():
    db = get_db()
    query = request.args.get("q", "").strip()[:80]
    category_slug = request.args.get("category", "").strip()[:40]
    sort = request.args.get("sort", "rating")
    if sort not in SORT_SQL:
        sort = "rating"

    categories = get_categories(db)
    active_category = next(
        (category for category in categories if category["slug"] == category_slug),
        None,
    )
    if active_category is None:
        category_slug = ""

    conditions = ["c.published = 1"]
    params = []
    if query:
        conditions.append("instr(c.search_text, ?) > 0")
        params.append(normalize_search(query))
    if active_category is not None:
        conditions.append("cat.slug = ?")
        params.append(active_category["slug"])

    results = db.execute(
        CARD_SELECT
        + " WHERE "
        + " AND ".join(conditions)
        + " ORDER BY "
        + SORT_SQL[sort],
        params,
    ).fetchall()

    return render_template(
        "catalog.html",
        results=results,
        total=len(results),
        categories=categories,
        active_category=active_category,
        query=query,
        sort=sort,
    )


def render_collection(slug, review_form=None, review_errors=None):
    db = get_db()
    collection = find_collection(db, slug)
    if collection is None or not can_view(collection):
        abort(404)

    tools = db.execute(
        "SELECT * FROM tools WHERE collection_id = ? ORDER BY position, id",
        (collection["id"],),
    ).fetchall()
    sources = db.execute(
        "SELECT * FROM sources WHERE collection_id = ? ORDER BY id",
        (collection["id"],),
    ).fetchall()
    reviews = db.execute(
        """
        SELECT r.*, u.name AS user_name
        FROM reviews r
        JOIN users u ON u.id = r.user_id
        WHERE r.collection_id = ?
        ORDER BY r.created_at DESC, r.id DESC
        """,
        (collection["id"],),
    ).fetchall()

    my_review = None
    is_favorite = False
    if g.get("user") is not None:
        my_review = db.execute(
            "SELECT * FROM reviews WHERE collection_id = ? AND user_id = ?",
            (collection["id"], g.user["id"]),
        ).fetchone()
        is_favorite = (
            db.execute(
                "SELECT 1 FROM favorites WHERE user_id = ? AND collection_id = ?",
                (g.user["id"], collection["id"]),
            ).fetchone()
            is not None
        )

    if review_form is None:
        if my_review is not None:
            review_form = {"rating": my_review["rating"], "body": my_review["body"]}
        else:
            review_form = {"rating": 5, "body": ""}
    if review_errors is None:
        review_errors = {}

    return render_template(
        "collection.html",
        collection=collection,
        tools=tools,
        sources=sources,
        reviews=reviews,
        my_review=my_review,
        is_favorite=is_favorite,
        review_form=review_form,
        review_errors=review_errors,
    )


@bp.route("/collections/<slug>")
def collection_detail(slug):
    return render_collection(slug)


@bp.route("/collections/<slug>/reviews", methods=("POST",))
@login_required
def save_review(slug):
    db = get_db()
    collection = db.execute(
        "SELECT id, slug, published FROM collections WHERE slug = ?",
        (slug,),
    ).fetchone()
    if collection is None or not can_view(collection):
        abort(404)

    rating_raw = request.form.get("rating", "")
    body = request.form.get("body", "").strip()
    errors = {}
    rating = None
    try:
        rating = int(rating_raw)
    except (TypeError, ValueError):
        errors["rating"] = "Выберите оценку от 1 до 5."
    else:
        if rating < 1 or rating > 5:
            errors["rating"] = "Оценка должна быть от 1 до 5."

    if len(body) < 20:
        errors["body"] = "Расскажите чуть подробнее: нужно хотя бы 20 символов."
    if len(body) > 800:
        errors["body"] = "Текст не должен быть длиннее 800 символов."

    if errors:
        return render_collection(
            slug,
            review_form={"rating": rating or 5, "body": body},
            review_errors=errors,
        )

    existing = db.execute(
        "SELECT id FROM reviews WHERE collection_id = ? AND user_id = ?",
        (collection["id"], g.user["id"]),
    ).fetchone()
    timestamp = now_utc()
    db.execute(
        """
        INSERT INTO reviews (collection_id, user_id, rating, body, created_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT (collection_id, user_id) DO UPDATE SET
            rating = excluded.rating,
            body = excluded.body,
            updated_at = excluded.created_at
        """,
        (collection["id"], g.user["id"], rating, body, timestamp),
    )
    db.commit()
    if existing is None:
        flash("Отзыв опубликован.", "success")
    else:
        flash("Отзыв обновлён.", "success")
    return redirect(url_for("public.collection_detail", slug=slug) + "#reviews")


@bp.route("/reviews/<int:review_id>/delete", methods=("POST",))
@login_required
def delete_review(review_id):
    db = get_db()
    review = db.execute(
        """
        SELECT r.id, r.user_id, c.slug
        FROM reviews r
        JOIN collections c ON c.id = r.collection_id
        WHERE r.id = ?
        """,
        (review_id,),
    ).fetchone()
    if review is None:
        abort(404)
    if review["user_id"] != g.user["id"] and g.user["role"] != "admin":
        abort(403)

    db.execute("DELETE FROM reviews WHERE id = ?", (review_id,))
    db.commit()
    flash("Отзыв удалён.", "info")
    target = safe_next(request.form.get("next")) or url_for(
        "public.collection_detail", slug=review["slug"]
    )
    return redirect(target)


@bp.route("/collections/<slug>/favorite", methods=("POST",))
@login_required
def toggle_favorite(slug):
    db = get_db()
    collection = db.execute(
        "SELECT id, slug, published FROM collections WHERE slug = ?",
        (slug,),
    ).fetchone()
    if collection is None or not can_view(collection):
        abort(404)

    existing = db.execute(
        "SELECT 1 FROM favorites WHERE user_id = ? AND collection_id = ?",
        (g.user["id"], collection["id"]),
    ).fetchone()
    if existing is None:
        db.execute(
            "INSERT INTO favorites (user_id, collection_id) VALUES (?, ?)",
            (g.user["id"], collection["id"]),
        )
        flash("Подборка добавлена в избранное.", "success")
    else:
        db.execute(
            "DELETE FROM favorites WHERE user_id = ? AND collection_id = ?",
            (g.user["id"], collection["id"]),
        )
        flash("Подборка убрана из избранного.", "info")
    db.commit()
    target = safe_next(request.form.get("next")) or url_for(
        "public.collection_detail", slug=slug
    )
    return redirect(target)


@bp.route("/favorites")
@login_required
def favorites():
    db = get_db()
    rows = db.execute(
        CARD_SELECT
        + " JOIN favorites f ON f.collection_id = c.id AND f.user_id = ?"
        + " WHERE c.published = 1 ORDER BY f.created_at DESC, c.title ASC",
        (g.user["id"],),
    ).fetchall()
    return render_template("favorites.html", results=rows)


@bp.route("/method")
def method():
    db = get_db()
    return render_template(
        "method.html",
        stats=get_stats(db),
        last_updated=get_last_updated(db),
    )
