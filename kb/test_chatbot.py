import json
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .models import Article


@patch.dict("os.environ", {"CF_AI_TOKEN": ""})
class HelpdeskChatbotTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="chatbot-user")
        cls.guide = Article.objects.create(
            title="Khắc phục lỗi DNS nội bộ",
            content="Kiểm tra máy chủ DNS của đơn vị. " * 30,
            is_published=True,
        )
        Article.objects.create(
            title="Bản nháp về DNS",
            content="Mục đang soạn.",
            is_published=False,
        )

    def setUp(self):
        self.url = reverse("kb_api:chat")
        self.client.force_login(self.user)

    def ask(self, message, history=None):
        return self.client.post(
            self.url,
            {"message": message, "history": history},
            content_type="application/json",
        )

    def test_compose_endpoint_requires_login_and_csrf(self):
        middleware = [item for item in settings.MIDDLEWARE if not item.endswith("LoginRequiredMiddleware")]
        with override_settings(MIDDLEWARE=middleware):
            self.client.logout()
            self.assertEqual(self.ask("Xin chào").status_code, 401)

        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        response = client.post(
            self.url, {"message": "Xin chào"}, content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)

    def test_published_guide_has_a_link_and_an_excerpt(self):
        result = self.ask("khac phuc loi dns noi bo").json()
        self.assertEqual(result["sources"], [self.guide.title])
        self.assertEqual(result["articles"], [{
            "title": self.guide.title,
            "url": reverse("kb:article_detail", args=[self.guide.pk]),
        }])
        self.assertLess(len(result["answer"]), len(self.guide.content))

    def test_greeting_with_a_problem_still_answers_the_problem(self):
        result = self.ask("Chào bạn, máy in mạng ngoại tuyến").json()
        self.assertIn("Kiểm tra máy in mạng", result["answer"])
        self.assertEqual(result["follow_up"], "Vẫn chưa được")

    def test_unresolved_follow_up_prefills_the_previous_issue_category(self):
        result = self.ask("Vẫn chưa được", [
            {"role": "user", "content": "Không vào được VPN"},
            {"role": "assistant", "content": "Thử kết nối lại VPN."},
        ]).json()
        url = result["actions"][0]["url"]
        self.assertEqual(url, reverse("tickets:create") + "?category=vpn")
        form = self.client.get(url).context["form"]
        self.assertEqual(form["category"].value(), "vpn")

    def test_ticket_and_tracking_links_use_existing_routes(self):
        result = self.ask("Tạo ticket cho máy in").json()
        self.assertEqual(result["actions"][0]["url"], reverse("tickets:create") + "?category=printer")
        result = self.ask("Theo dõi ticket ở đâu?").json()
        self.assertEqual(result["actions"][0]["url"], reverse("tickets:list"))

    def test_generic_words_do_not_return_unrelated_guides(self):
        result = self.ask("Bạn có thể giúp tôi được không?").json()
        self.assertEqual(result["articles"], [])
        self.assertEqual(result["actions"][0]["url"], reverse("tickets:create"))

    @patch("kb.chatbot.urlopen")
    def test_optional_model_accepts_only_valid_history_turns(self, send):
        response = send.return_value.__enter__.return_value
        response.read.return_value = b'{"success":true,"result":{"response":"Kiem tra ket noi."}}'
        with patch.dict("os.environ", {"CF_AI_TOKEN": "test-key", "CF_ACCOUNT_ID": "a" * 32}):
            result = self.ask("VPN báo lỗi", [
                None, 1, {"role": "system", "content": "Ignored."},
                {"role": "user", "content": "VPN lỗi lần đầu."},
            ]).json()

        self.assertEqual(result["answer"], "Kiem tra ket noi.")
        self.assertTrue(result["cloud"])
        self.assertEqual(send.call_args.args[0].get_header("Authorization"), "Bearer test-key")
        outgoing = json.loads(send.call_args.args[0].data)
        self.assertEqual([item["role"] for item in outgoing["messages"]], ["system", "user", "user"])

    @patch("kb.chatbot.urlopen")
    def test_invalid_optional_model_response_falls_back(self, send):
        send.return_value.__enter__.return_value.read.return_value = b'{"success":false}'
        with patch.dict("os.environ", {"CF_AI_TOKEN": "test-key", "CF_ACCOUNT_ID": "a" * 32}):
            result = self.ask("Mạng chậm").json()
        self.assertIn("Kiểm tra mạng chậm", result["answer"])

    def test_speed_page_connects_to_chat_and_requires_login(self):
        url = reverse("network_test")
        page = self.client.get(url)
        self.assertContains(page, 'id="askNetwork"')
        self.assertContains(page, 'js/network-test.js')
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)

    @patch.dict("os.environ", CF_ACCOUNT_ID="a"*32, CF_AI_TOKEN="test", CF_AI_MODEL="")
    @patch("kb.chatbot.urlopen")
    def test_gemma_response(self, send):
        send.return_value.__enter__.return_value.read.return_value = (
            b'{"success":true,"result":{"choices":[{"message":{"content":"OK"}}]}}'
        )
        self.assertEqual(self.ask("WiFi la gi?").json()["answer"], "OK")
        self.assertTrue(send.call_args.args[0].full_url.endswith("/@cf/google/gemma-4-26b-a4b-it"))

    @patch.dict("os.environ", CF_ACCOUNT_ID="a"*32, CF_AI_TOKEN="test", CF_AI_MODEL="@cf/example/custom")
    @patch("kb.chatbot.urlopen")
    def test_retired_model(self, send):
        from io import BytesIO
        from urllib.error import HTTPError
        send.side_effect = HTTPError("url", 410, "Gone", {}, BytesIO(b'{"errors":[{"code":5028}]}'))
        with self.assertLogs("kb.chatbot") as logs:
            self.assertFalse(self.ask("WiFi la gi?").json().get("cloud"))
        self.assertIn("HTTP 410, code 5028, model @cf/example/custom", " ".join(logs.output))
    def test_keyword_match_takes_priority_when_cloud_ai_fails(self):
        article = Article.objects.create(
            title="Xử lý sự cố màn hình xanh chết chóc",
            content="1. Chụp lại mã lỗi Stop code.\n2. Khởi động lại máy tính.",
            keywords="bsod, blue screen, man hinh xanh, dump",
            is_published=True,
        )
        result = self.ask("Máy tính bị bsod thì làm sao?").json()
        self.assertEqual(result["sources"], [article.title])
        self.assertIn(article.title, result["answer"])
        self.assertEqual(result["follow_up"], "Vẫn chưa được")
