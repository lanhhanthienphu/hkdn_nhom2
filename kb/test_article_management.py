from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import Client, TestCase
from django.urls import reverse

from accounts.models import Role
from .models import Article


class ArticleManagementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.superuser = User.objects.create_superuser(username="kb-superuser")
        cls.admin = User.objects.create_user(username="kb-role-admin")
        cls.admin.profile.role = Role.objects.get(name="admin")
        cls.admin.profile.save()
        cls.user = User.objects.create_user(username="kb-reader")
        cls.technician = User.objects.create_user(username="kb-technician")
        cls.technician.profile.role = Role.objects.get(name="technician")
        cls.technician.profile.save()
        cls.staff = User.objects.create_user(username="kb-ordinary-staff", is_staff=True)
        cls.staff.user_permissions.set(Permission.objects.filter(
            content_type__app_label="kb", content_type__model="article",
        ))
        cls.draft = Article.objects.create(
            title="Nội dung bản nháp riêng", content="Thông tin chỉ dành cho quản trị viên.",
            keywords="draft-private-keyword", is_published=False,
        )
        cls.published = Article.objects.create(
            title="Bài đã xuất bản", content="Kiểm tra kết nối và cáp mạng.",
            keywords="visible-test-keyword", is_published=True,
        )

    def setUp(self):
        self.create_url = reverse("kb:article_create")
        self.list_url = reverse("kb:article_list")
        self.data = {
            "title": "Hướng dẫn xử lý lỗi mới",
            "content": "Bước 1: Kiểm tra kết nối.\nBước 2: Thử lại.",
            "keywords": "wifi, vpn, unique-created-keyword",
            "is_published": "on",
        }

    def detail_url(self, article):
        return reverse("kb:article_detail", args=[article.pk])

    def edit_url(self, article):
        return reverse("kb:article_edit", args=[article.pk])

    def test_admins_get_article_shortcut_and_users_keep_ticket_shortcut(self):
        ticket_link = 'href="' + reverse("tickets:create") + '"'
        create_link = 'href="' + self.create_url + '"'
        for admin in (self.superuser, self.admin):
            self.client.force_login(admin)
            for url in (self.list_url, reverse("tickets:admin_dashboard"),
                        reverse("tickets:list"), reverse("tickets:home")):
                with self.subTest(admin=admin.username, url=url):
                    response = self.client.get(url)
                    self.assertContains(response, create_link)
                    self.assertContains(response, "data-kb-create-shortcut")
                    self.assertNotContains(response, ticket_link)
                    self.assertNotContains(response, "data-ticket-create-shortcut")
            self.assertContains(self.client.get(self.list_url), "data-kb-create-action")

        for user in (self.user, self.technician, self.staff):
            self.client.force_login(user)
            response = self.client.get(self.list_url)
            self.assertContains(response, ticket_link)
            self.assertContains(response, "data-ticket-create-shortcut")
            self.assertNotContains(response, create_link)
            self.assertNotContains(response, "data-kb-create-action")

    def test_superuser_and_nonstaff_helpdesk_admin_can_create_articles(self):
        for admin in (self.superuser, self.admin):
            self.client.force_login(admin)
            form_response = self.client.get(self.create_url)
            for field in ("title", "content", "keywords", "is_published"):
                self.assertContains(form_response, f'name="{field}"')
            data = {**self.data, "title": self.data["title"] + admin.username}
            response = self.client.post(self.create_url, data)
            article = Article.objects.get(title=data["title"])
            self.assertRedirects(response, self.detail_url(article))
            self.assertEqual(article.content, data["content"])
            self.assertEqual(article.keywords, data["keywords"])
            self.assertTrue(article.is_published)
            self.assertIsNotNone(article.created_at)

    def test_published_article_appears_in_reader_and_api_keyword_search(self):
        self.client.force_login(self.admin)
        self.client.post(self.create_url, self.data)
        article = Article.objects.get(title=self.data["title"])

        self.client.force_login(self.user)
        response = self.client.get(self.list_url, {"q": "unique-created-keyword"})
        self.assertEqual(list(response.context["articles"]), [article])
        self.assertContains(self.client.get(self.detail_url(article)), "Bước 1")
        response = self.client.get(reverse("kb_api:article_list"), {"q": "unique-created-keyword"})
        self.assertEqual(response.json()["count"], 1)
        self.assertEqual(response.json()["results"][0]["id"], article.pk)

    def test_draft_visible_to_admin_then_can_be_published_or_unpublished(self):
        self.client.force_login(self.admin)
        data = {**self.data}
        data.pop("is_published")
        response = self.client.post(self.create_url, data)
        article = Article.objects.get(title=data["title"])
        self.assertFalse(article.is_published)
        self.assertRedirects(response, self.detail_url(article))
        self.assertContains(self.client.get(self.list_url), article.title)
        self.assertContains(self.client.get(self.detail_url(article)), "Bản nháp")

        self.client.force_login(self.user)
        self.assertNotContains(self.client.get(self.list_url), article.title)
        self.assertEqual(self.client.get(self.detail_url(article)).status_code, 404)
        self.assertEqual(self.client.get(reverse("kb_api:article_detail", args=[article.pk])).status_code, 404)

        self.client.force_login(self.admin)
        response = self.client.post(self.edit_url(article), {
            **self.data, "title": "Bài hướng dẫn đã cập nhật",
        })
        self.assertRedirects(response, self.detail_url(article))
        article.refresh_from_db()
        self.assertTrue(article.is_published)
        self.assertEqual(article.title, "Bài hướng dẫn đã cập nhật")
        self.assertEqual(Article.objects.filter(pk=article.pk).count(), 1)

        self.client.force_login(self.user)
        self.assertContains(self.client.get(self.detail_url(article)), article.title)
        self.client.force_login(self.admin)
        self.client.post(self.edit_url(article), data)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.detail_url(article)).status_code, 404)

    def test_admin_can_view_existing_drafts_only_while_published_api_stays_read_only(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(self.list_url), self.draft.title)
        self.assertContains(self.client.get(self.detail_url(self.draft)), self.draft.content)
        self.assertEqual(self.client.get(reverse("kb_api:article_detail", args=[self.draft.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("kb_api:article_list"), self.data).status_code, 405)
        for reader in (self.user, self.technician, self.staff):
            self.client.force_login(reader)
            self.assertNotContains(self.client.get(self.list_url, {"q": self.draft.keywords}), self.draft.title)
            self.assertEqual(self.client.get(self.detail_url(self.draft)).status_code, 404)

    def test_reader_technician_and_staff_with_django_permissions_cannot_write(self):
        count = Article.objects.count()
        for reader in (self.user, self.technician, self.staff):
            self.client.force_login(reader)
            for url in (self.create_url, self.edit_url(self.published), self.edit_url(self.draft)):
                with self.subTest(reader=reader.username, url=url):
                    self.assertEqual(self.client.get(url).status_code, 403)
                    self.assertEqual(self.client.post(url, self.data).status_code, 403)
        self.assertEqual(Article.objects.count(), count)
        self.published.refresh_from_db()
        self.assertEqual(self.published.title, "Bài đã xuất bản")

    def test_django_admin_article_write_still_requires_helpdesk_admin_role(self):
        self.client.force_login(self.staff)
        for url in (reverse("admin:kb_article_add"),
                    reverse("admin:kb_article_change", args=[self.published.pk])):
            self.assertEqual(self.client.get(url).status_code, 403)
            self.assertEqual(self.client.post(url, self.data).status_code, 403)
        self.client.force_login(self.superuser)
        self.assertEqual(self.client.get(reverse("admin:kb_article_add")).status_code, 200)

    def test_anonymous_user_redirected_and_csrf_is_enforced(self):
        response = self.client.get(self.create_url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        for url in (self.create_url, self.edit_url(self.published)):
            self.assertEqual(client.post(url, self.data).status_code, 403)

    def test_invalid_article_is_not_created(self):
        self.client.force_login(self.admin)
        count = Article.objects.count()
        for data, field in (({"title": "   ", "content": "Bài viết"}, "title"),
                            ({"title": "x" * 201, "content": "Bài viết"}, "title"),
                            ({"title": "Tiêu đề", "content": "   "}, "content")):
            response = self.client.post(self.create_url, data)
            self.assertEqual(response.status_code, 200)
            self.assertIn(field, response.context["form"].errors)
        self.assertEqual(Article.objects.count(), count)

    def test_article_content_is_rendered_as_text(self):
        self.client.force_login(self.admin)
        article = Article.objects.create(
            title="Kiểm thử nội dung", content="<script>alert(1)</script>", is_published=True,
        )
        self.client.force_login(self.user)
        response = self.client.get(self.detail_url(article))
        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")
        self.assertNotContains(response, "<script>alert(1)</script>")
