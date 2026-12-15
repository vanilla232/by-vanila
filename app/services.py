import re
from datetime import datetime, timezone
from urllib.parse import urlparse

TRANSLIT = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "g",
    "д": "d",
    "е": "e",
    "ё": "e",
    "ж": "zh",
    "з": "z",
    "и": "i",
    "й": "y",
    "к": "k",
    "л": "l",
    "м": "m",
    "н": "n",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "у": "u",
    "ф": "f",
    "х": "kh",
    "ц": "ts",
    "ч": "ch",
    "ш": "sh",
    "щ": "shch",
    "ъ": "",
    "ы": "y",
    "ь": "",
    "э": "e",
    "ю": "yu",
    "я": "ya",
}


def now_utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def normalize_search(value):
    return " ".join((value or "").lower().replace("ё", "е").split())


def slugify(value):
    parts = []
    for char in value.lower():
        if char in TRANSLIT:
            parts.append(TRANSLIT[char])
        elif char.isascii() and char.isalnum():
            parts.append(char)
        else:
            parts.append("-")
    slug = re.sub(r"-+", "-", "".join(parts)).strip("-")
    return slug[:80].strip("-") or "podborka"


def unique_slug(db, title, exclude_id=None):
    base = slugify(title)
    slug = base
    number = 2
    while True:
        if exclude_id is None:
            row = db.execute(
                "SELECT id FROM collections WHERE slug = ?",
                (slug,),
            ).fetchone()
        else:
            row = db.execute(
                "SELECT id FROM collections WHERE slug = ? AND id <> ?",
                (slug, exclude_id),
            ).fetchone()
        if row is None:
            return slug
        slug = f"{base}-{number}"
        number += 1


def refresh_search_text(db, collection_id):
    collection = db.execute(
        """
        SELECT c.title, c.summary, c.intro, c.need_to_know, c.marketing_note,
               cat.name AS category_name
        FROM collections c
        JOIN categories cat ON cat.id = c.category_id
        WHERE c.id = ?
        """,
        (collection_id,),
    ).fetchone()
    if collection is None:
        return

    tool_names = [
        row["name"]
        for row in db.execute(
            "SELECT name FROM tools WHERE collection_id = ? ORDER BY position, id",
            (collection_id,),
        ).fetchall()
    ]
    parts = [
        collection["title"],
        collection["summary"],
        collection["intro"],
        collection["need_to_know"],
        collection["marketing_note"],
        collection["category_name"],
        *tool_names,
    ]
    db.execute(
        "UPDATE collections SET search_text = ? WHERE id = ?",
        (normalize_search(" ".join(parts)), collection_id),
    )


def touch_collection(db, collection_id):
    db.execute(
        "UPDATE collections SET updated_at = ? WHERE id = ?",
        (now_utc(), collection_id),
    )


def is_http_url(value):
    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    return (
        parsed.scheme in ("http", "https")
        and bool(parsed.netloc)
        and not any(char.isspace() for char in value)
    )
