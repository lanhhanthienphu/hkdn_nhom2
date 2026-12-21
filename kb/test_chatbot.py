import json
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .models import Article


@patch.dict("os.environ", {"DEPLOY_API_KEY": ""})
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
        response.read.return_value = b'{"choices":[{"message":{"content":"Kiem tra ket noi."}}]}'
        with patch.dict("os.environ", {"DEPLOY_API_KEY": "test-key", "DEPLOY_AI_BASE_URL": "", "DEPLOY_AI_MODEL": "", "DEPLOY_REASONING_EFFORT": ""}):
            result = self.ask("VPN báo lỗi", [
                None, 1, {"role": "system", "content": "Ignored."},
                {"role": "user", "content": "VPN lỗi lần đầu."},
            ]).json()

        self.assertEqual(result["answer"], "Kiem tra ket noi.")
        self.assertTrue(result["cloud"])
        self.assertEqual(send.call_args.args[0].get_header("Authorization"), "Bearer test-key")
        outgoing = json.loads(send.call_args.args[0].data)
        self.assertEqual([item["role"] for item in outgoing["messages"]], ["system", "user", "user"])
        self.assertEqual(outgoing["reasoning_effort"], "none")
        self.assertEqual(outgoing["max_completion_tokens"], 600)

    @patch("kb.chatbot.urlopen")
    def test_invalid_optional_model_response_falls_back(self, send):
        send.return_value.__enter__.return_value.read.return_value = b'{"error":{"code":"rate_limit"}}'
        with patch.dict("os.environ", {"DEPLOY_API_KEY": "test-key"}):
            result = self.ask("Mạng chậm").json()
        self.assertIn("Kiểm tra mạng chậm", result["answer"])

    @patch("kb.chatbot.urlopen")
    def test_reasoning_only_response_does_not_leak_and_falls_back(self, send):
        send.return_value.__enter__.return_value.read.return_value = (
            b'{"choices":[{"message":{"content":"","reasoning_content":"Secret internal thought"}}]}'
        )
        with patch.dict("os.environ", {"DEPLOY_API_KEY": "test-key"}):
            result = self.ask("Mạng chậm").json()
        self.assertFalse(result.get("cloud"))
        self.assertNotIn("Secret internal thought", result["answer"])
        self.assertIn("Kiểm tra mạng chậm", result["answer"])

    def test_speed_page_connects_to_chat_and_requires_login(self):
        url = reverse("network_test")
        page = self.client.get(url)
        self.assertContains(page, 'id="askNetwork"')
        self.assertContains(page, 'js/network-test.js')
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)

    @patch.dict("os.environ", DEPLOY_API_KEY="test", DEPLOY_AI_BASE_URL="", DEPLOY_AI_MODEL="", DEPLOY_REASONING_EFFORT="")
    @patch("kb.chatbot.urlopen")
    def test_deepseek_response(self, send):
        send.return_value.__enter__.return_value.read.return_value = (
            b'{"choices":[{"message":{"content":"OK","reasoning_content":"ignored"}}]}'
        )
        result = self.ask("WiFi la gi?").json()
        self.assertEqual(result["answer"], "OK")
        self.assertTrue(result["cloud"])
        self.assertEqual(
            send.call_args.args[0].full_url,
            "https://api-cdn.deploy.com/api/v1/chat/completions",
        )
        outgoing = json.loads(send.call_args.args[0].data)
        self.assertEqual(outgoing["model"], "deepseek-ai/deepseek-v4.1-flash-1214")
        self.assertEqual(outgoing["reasoning_effort"], "none")

    @patch("kb.chatbot.urlopen")
    def test_reasoning_effort_env_and_endpoint_override(self, send):
        send.return_value.__enter__.return_value.read.return_value = (
            b'{"choices":[{"message":{"content":"OK"}}]}'
        )
        with patch.dict("os.environ", {
            "DEPLOY_API_KEY": "test",
            "DEPLOY_AI_BASE_URL": "https://example-ai.test/v1/chat/completions",
            "DEPLOY_REASONING_EFFORT": "25",
        }):
            self.assertEqual(self.ask("WiFi la gi?").json()["answer"], "OK")
        self.assertEqual(
            send.call_args.args[0].full_url,
            "https://example-ai.test/v1/chat/completions",
        )
        self.assertEqual(json.loads(send.call_args.args[0].data)["reasoning_effort"], 25)

        with patch.dict("os.environ", {
            "DEPLOY_API_KEY": "test",
            "DEPLOY_AI_BASE_URL": "http://insecure.example.test/v1",
        }):
            self.assertFalse(self.ask("WiFi la gi?").json().get("cloud"))

    @patch.dict("os.environ", DEPLOY_API_KEY="test", DEPLOY_AI_MODEL="custom/model")
    @patch("kb.chatbot.urlopen")
    def test_retired_model(self, send):
        from io import BytesIO
        from urllib.error import HTTPError
        send.side_effect = HTTPError("url", 410, "Gone", {}, BytesIO(b'{"error":{"code":"model_not_found"}}'))
        with self.assertLogs("kb.chatbot") as logs:
            self.assertFalse(self.ask("WiFi la gi?").json().get("cloud"))
        self.assertIn("HTTP 410, code model_not_found, model custom/model", " ".join(logs.output))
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
