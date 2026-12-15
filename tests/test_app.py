import os
import tempfile
import unittest

from werkzeug.security import check_password_hash

from app import create_app
from app.db import get_db, init_db


class AppTestCase(unittest.TestCase):
    def setUp(self):
        self.temp_directory = tempfile.TemporaryDirectory()
        self.database_path = os.path.join(self.temp_directory.name, "test.sqlite")
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret-key",
                "DATABASE": self.database_path,
                "AUTO_INIT": False,
            }
        )
        with self.app.app_context():
            init_db()
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_directory.cleanup()

    def csrf(self):
        with self.client.session_transaction() as session:
            token = session.get("csrf_token")
        if not token:
            self.client.get("/")
            with self.client.session_transaction() as session:
                token = session.get("csrf_token")
        return token

    def post(self, path, data=None, follow_redirects=False):
        payload = dict(data or {})
        payload.setdefault("csrf_token", self.csrf())
        return self.client.post(
            path,
            data=payload,
            follow_redirects=follow_redirects,
        )

    def login(self, email="demo@byvanilla.local", password="demo12345", next_url=None):
        data = {"email": email, "password": password}
        if next_url:
            data["next"] = next_url
        return self.post("/login", data=data, follow_redirects=True)

    def register(self, name="Тестовый читатель", email="reader@example.com"):
        return self.post(
            "/register",
            data={
                "name": name,
                "email": email,
                "password": "password123",
                "password_repeat": "password123",
            },
            follow_redirects=True,
        )

    def logout(self):
        return self.post("/logout", follow_redirects=True)

    def test_home_page(self):
        response = self.client.get("/")
        page = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Один вопрос.", page)
        self.assertIn("Сжать PDF", page)
        self.assertIn("Все подборки", page)
        self.assertIn("<dd>18</dd>", page)
        self.assertIn("by Vanilla", page)
        self.assertIn("https://github.com/vanilla232", page)

    def test_catalog_search_is_case_insensitive(self):
        response = self.client.get("/collections", query_string={"q": "КАШУ"})
        page = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Сжать PDF и не превратить текст в кашу", page)
        self.assertNotIn("Хранить пароли и не потерять доступ", page)

        response = self.client.get("/collections", query_string={"q": "ПАРОЛИ"})
        page = response.get_data(as_text=True)
        self.assertIn("Хранить пароли и не потерять доступ", page)
        self.assertNotIn("Найти различия в двух версиях текста", page)

    def test_catalog_category_filter(self):
        response = self.client.get("/collections", query_string={"category": "reading"})
        page = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Читать статьи без рекламы", page)
        self.assertNotIn("Записать экран без водяного знака", page)

    def test_catalog_query_is_escaped(self):
        response = self.client.get(
            "/collections",
            query_string={"q": "<script>alert(1)</script>"},
        )
        page = response.get_data(as_text=True)
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)

    def test_collection_detail_contains_tools_sources_and_reviews(self):
        response = self.client.get("/collections/compress-pdf")
        page = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Stirling PDF", page)
        self.assertIn("iLovePDF", page)
        self.assertIn("https://www.ilovepdf.com/help/security", page)
        self.assertIn("Официальные источники", page)
        self.assertIn("Анна Соколова", page)

    def test_register_login_logout(self):
        response = self.register()
        page = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Аккаунт создан", page)
        self.assertIn("Выйти", page)

        response = self.logout()
        self.assertIn("Вы вышли из аккаунта", response.get_data(as_text=True))

        response = self.login(email="reader@example.com", password="password123")
        page = response.get_data(as_text=True)
        self.assertIn("Вы вошли в аккаунт", page)
        self.assertIn("Избранное", page)

    def test_register_validation_and_duplicate_email(self):
        response = self.post(
            "/register",
            data={
                "name": "А",
                "email": "wrong",
                "password": "short",
                "password_repeat": "other",
            },
        )
        page = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Укажите имя от 2 до 40 символов", page)
        self.assertIn("Проверьте адрес электронной почты", page)
        self.assertIn("Пароли не совпадают", page)
        with self.app.app_context():
            count = get_db().execute("SELECT COUNT(*) FROM users WHERE email = 'wrong'").fetchone()[0]
        self.assertEqual(count, 0)

        self.register(email="duplicate@example.com")
        self.logout()
        response = self.register(email="duplicate@example.com")
        self.assertIn("уже существует", response.get_data(as_text=True))

    def test_login_error_is_generic(self):
        response = self.login(email="nobody@example.com", password="password123")
        page = response.get_data(as_text=True)
        self.assertIn("Неверный email или пароль", page)

    def test_csrf_is_required(self):
        response = self.client.post(
            "/login",
            data={"email": "demo@byvanilla.local", "password": "demo12345"},
        )
        self.assertEqual(response.status_code, 400)

        self.client.get("/")
        response = self.client.post(
            "/login",
            data={
                "email": "demo@byvanilla.local",
                "password": "demo12345",
                "csrf_token": "wrong-token",
            },
        )
        self.assertEqual(response.status_code, 400)

    def test_login_blocks_open_redirect(self):
        response = self.post(
            "/login",
            data={
                "email": "demo@byvanilla.local",
                "password": "demo12345",
                "next": "https://evil.example/steal",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/")

        self.logout()
        response = self.post(
            "/login",
            data={
                "email": "demo@byvanilla.local",
                "password": "demo12345",
                "next": "/favorites",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/favorites"))

    def test_password_is_hashed(self):
        with self.app.app_context():
            user = get_db().execute(
                "SELECT password_hash FROM users WHERE email = ?",
                ("demo@byvanilla.local",),
            ).fetchone()
        self.assertNotEqual(user["password_hash"], "demo12345")
        self.assertTrue(check_password_hash(user["password_hash"], "demo12345"))

    def test_favorites_toggle(self):
        self.register()
        response = self.post(
            "/collections/compress-pdf/favorite",
            data={"next": "/collections/compress-pdf"},
            follow_redirects=True,
        )
        page = response.get_data(as_text=True)
        self.assertIn("Подборка добавлена в избранное", page)

        response = self.client.get("/favorites")
        self.assertIn("Сжать PDF и не превратить текст в кашу", response.get_data(as_text=True))

        response = self.post(
            "/collections/compress-pdf/favorite",
            data={"next": "/favorites"},
            follow_redirects=True,
        )
        self.assertIn("Подборка убрана из избранного", response.get_data(as_text=True))
        response = self.client.get("/favorites")
        self.assertIn("Пока пусто", response.get_data(as_text=True))

    def test_favorites_requires_login(self):
        response = self.client.get("/favorites")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])

    def test_review_create_update_delete(self):
        self.register()
        response = self.post(
            "/collections/compress-pdf/reviews",
            data={
                "rating": "3",
                "body": "Проверил сервис на обычном скане, результат устроил, но подпись стала чуть мягче.",
            },
            follow_redirects=True,
        )
        page = response.get_data(as_text=True)
        self.assertIn("Отзыв опубликован", page)
        self.assertIn("Проверил сервис на обычном скане", page)

        with self.app.app_context():
            db = get_db()
            review = db.execute(
                """
                SELECT r.id, r.rating, r.body
                FROM reviews r
                JOIN users u ON u.id = r.user_id
                WHERE u.email = 'reader@example.com'
                """
            ).fetchone()
            count = db.execute("SELECT COUNT(*) FROM reviews WHERE collection_id = 1").fetchone()[0]
        self.assertEqual(review["rating"], 3)
        self.assertEqual(count, 4)
        review_id = review["id"]

        response = self.post(
            "/collections/compress-pdf/reviews",
            data={
                "rating": "5",
                "body": "Обновил отзыв после повторной проверки: качество нормальное, если не выбирать сильное сжатие.",
            },
            follow_redirects=True,
        )
        page = response.get_data(as_text=True)
        self.assertIn("Отзыв обновлён", page)
        with self.app.app_context():
            db = get_db()
            review = db.execute("SELECT rating, body FROM reviews WHERE id = ?", (review_id,)).fetchone()
            count = db.execute(
                "SELECT COUNT(*) FROM reviews WHERE id = ?",
                (review_id,),
            ).fetchone()[0]
        self.assertEqual(review["rating"], 5)
        self.assertIn("Обновил отзыв", review["body"])
        self.assertEqual(count, 1)

        response = self.post(
            f"/reviews/{review_id}/delete",
            data={"next": "/collections/compress-pdf"},
            follow_redirects=True,
        )
        self.assertIn("Отзыв удалён", response.get_data(as_text=True))
        with self.app.app_context():
            count = get_db().execute(
                "SELECT COUNT(*) FROM reviews WHERE user_id = (SELECT id FROM users WHERE email = 'reader@example.com')"
            ).fetchone()[0]
        self.assertEqual(count, 0)

    def test_review_validation(self):
        self.register()
        response = self.post(
            "/collections/compress-pdf/reviews",
            data={"rating": "9", "body": "коротко"},
        )
        page = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Оценка должна быть от 1 до 5", page)
        self.assertIn("нужно хотя бы 20 символов", page)
        with self.app.app_context():
            count = get_db().execute("SELECT COUNT(*) FROM reviews").fetchone()[0]
        self.assertEqual(count, 18)

    def test_review_xss_is_escaped(self):
        self.register()
        body = '<script>alert("x")</script> и ещё немного текста для проверки'
        response = self.post(
            "/collections/compress-pdf/reviews",
            data={"rating": "4", "body": body},
            follow_redirects=True,
        )
        page = response.get_data(as_text=True)
        self.assertIn("&lt;script&gt;", page)
        self.assertNotIn('<script>alert("x")</script>', page)

    def test_review_delete_requires_owner_or_admin(self):
        self.register(email="owner@example.com")
        self.post(
            "/collections/compress-pdf/reviews",
            data={
                "rating": "4",
                "body": "Мой отзыв для проверки прав доступа, всё прошло нормально.",
            },
            follow_redirects=True,
        )
        with self.app.app_context():
            review_id = get_db().execute(
                "SELECT r.id FROM reviews r JOIN users u ON u.id = r.user_id WHERE u.email = 'owner@example.com'"
            ).fetchone()["id"]
        self.logout()
        self.login()
        response = self.post(f"/reviews/{review_id}/delete", data={})
        self.assertEqual(response.status_code, 403)
        with self.app.app_context():
            exists = get_db().execute("SELECT 1 FROM reviews WHERE id = ?", (review_id,)).fetchone()
        self.assertIsNotNone(exists)

    def test_admin_access_control(self):
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])

        self.login()
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 403)

        self.logout()
        self.login(email="admin@byvanilla.local", password="admin12345")
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Все подборки", response.get_data(as_text=True))

    def test_unpublished_collection_is_hidden(self):
        with self.app.app_context():
            db = get_db()
            db.execute("UPDATE collections SET published = 0 WHERE slug = 'compress-pdf'")
            db.commit()
        self.assertEqual(self.client.get("/collections/compress-pdf").status_code, 404)

        self.login(email="admin@byvanilla.local", password="admin12345")
        response = self.client.get("/collections/compress-pdf")
        page = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Черновик", page)

    def test_admin_content_workflow(self):
        self.login(email="admin@byvanilla.local", password="admin12345")
        with self.app.app_context():
            category_id = get_db().execute(
                "SELECT id FROM categories WHERE slug = 'documents'"
            ).fetchone()["id"]
        response = self.post(
            "/admin/collections/new",
            data={
                "title": "Проверка сжатия",
                "category_id": str(category_id),
                "summary": "Краткое описание новой подборки для проверки административной части.",
                "intro": "Достаточно длинный вводный текст для новой подборки. Он проверяет сохранение и поиск.",
                "need_to_know": "Первый пункт проверки.\nВторой пункт проверки.",
                "marketing_note": "Отдельный текст о том, что продают и без чего можно обойтись.",
                "featured": "1",
                "published": "1",
            },
            follow_redirects=True,
        )
        page = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Подборка создана", page)
        with self.app.app_context():
            collection = get_db().execute(
                "SELECT id, slug FROM collections WHERE title = ?",
                ("Проверка сжатия",),
            ).fetchone()
        self.assertEqual(collection["slug"], "proverka-szhatiya")
        collection_id = collection["id"]

        response = self.post(
            f"/admin/collections/{collection_id}/tools/new",
            data={
                "name": "Тестовый инструмент",
                "url": "https://example.com/tool",
                "verdict": "enough",
                "note": "Проверочный инструмент для теста поиска и страницы подборки.",
                "position": "1",
            },
            follow_redirects=True,
        )
        self.assertIn("Инструмент добавлен", response.get_data(as_text=True))

        response = self.post(
            f"/admin/collections/{collection_id}/sources/new",
            data={
                "title": "Официальная документация",
                "publisher": "Example",
                "url": "https://example.com/docs",
            },
            follow_redirects=True,
        )
        self.assertIn("Источник добавлен", response.get_data(as_text=True))

        response = self.client.get("/collections", query_string={"q": "Тестовый инструмент"})
        page = response.get_data(as_text=True)
        self.assertIn("Проверка сжатия", page)

        response = self.client.get("/collections/proverka-szhatiya")
        page = response.get_data(as_text=True)
        self.assertIn("Тестовый инструмент", page)
        self.assertIn("https://example.com/docs", page)

        with self.app.app_context():
            tool_id = get_db().execute(
                "SELECT id FROM tools WHERE name = ?",
                ("Тестовый инструмент",),
            ).fetchone()["id"]
        self.post(f"/admin/tools/{tool_id}/delete", data={}, follow_redirects=True)
        response = self.client.get("/collections", query_string={"q": "Тестовый инструмент"})
        self.assertIn("Ничего не нашлось", response.get_data(as_text=True))

        self.post(
            f"/admin/collections/{collection_id}/delete",
            data={},
            follow_redirects=True,
        )
        with self.app.app_context():
            exists = get_db().execute(
                "SELECT 1 FROM collections WHERE id = ?",
                (collection_id,),
            ).fetchone()
        self.assertIsNone(exists)

    def test_not_found_page(self):
        response = self.client.get("/collections/does-not-exist")
        self.assertEqual(response.status_code, 404)
        self.assertIn("Страница не найдена", response.get_data(as_text=True))

    def test_security_headers(self):
        response = self.client.get("/")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        self.assertIn("default-src 'self'", response.headers["Content-Security-Policy"])


if __name__ == "__main__":
    unittest.main()
