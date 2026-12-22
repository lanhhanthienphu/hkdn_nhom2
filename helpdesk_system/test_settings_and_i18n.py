from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import translation

from tickets.forms import TicketForm
from tickets.models import Ticket

User = get_user_model()


class SettingsAndI18nTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="sv001",
            email="sv001@ut.edu.vn",
            password="StrongPassword123!",
            first_name="Minh",
            last_name="Nguyen",
        )

    def test_settings_requires_login(self):
        resp = self.client.get(reverse("settings"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse("accounts:login"), resp.url)

    def test_sidebar_has_settings_and_header_has_no_theme_toggle(self):
        self.client.force_login(self.user)
        resp = self.client.get(reverse("settings"))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode("utf-8")

        # Settings link exists in sidebar right above sidebar-footer
        settings_pos = html.find('class="sidebar-settings-wrap"')
        footer_pos = html.find('class="sidebar-footer"')
        self.assertNotEqual(settings_pos, -1)
        self.assertNotEqual(footer_pos, -1)
        self.assertLess(settings_pos, footer_pos)
        self.assertIn('href="/settings/"', html)
        self.assertIn("bi-gear", html)

        # Header does not contain the old theme toggle button
        topbar_start = html.find('<header class="topbar">')
        topbar_end = html.find("</header>", topbar_start)
        topbar_html = html[topbar_start:topbar_end]
        self.assertNotIn("data-theme-toggle", topbar_html)

        # No Live Preview + 5-card gallery + 3 modes + motion switch + Apply/Reset
        self.assertNotIn("data-preview-stage", html)
        self.assertNotIn('data-season-canvas="preview"', html)
        self.assertIn('data-season-canvas="sidebar"', html)
        self.assertIn('class="sidebar-season-bg"', html)
        for season in ("spring", "summer", "autumn", "winter", "classic", "usagi"):
            self.assertIn(f'data-select-season="{season}"', html)
            self.assertIn(f'data-quick-apply-season="{season}"', html)
        for img_path in ("xuan.jpg", "ha.jpg", "thu.jpg", "dong.jpg", "uth-logo.png", "usagi.png"):
            self.assertIn(img_path, html)
        for mode in ("light", "dark", "system"):
            self.assertIn(f'data-select-mode="{mode}"', html)
        self.assertIn("data-select-motion", html)
        self.assertIn("data-appearance-apply", html)
        self.assertIn("data-appearance-reset", html)

    def test_language_switch_persists_and_preserves_user_content(self):
        self.client.force_login(self.user)
        user_title = "Mat ket noi Wi-Fi phong B201"
        ticket = Ticket.objects.create(
            title=user_title,
            category="network",
            priority="normal",
            location="B201",
            description="Khong vao duoc mang tu sang",
            created_by=self.user,
        )

        # Switch to English
        resp = self.client.post(
            reverse("set_language"),
            {"language": "en", "next": reverse("settings")},
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            self.client.cookies[settings.LANGUAGE_COOKIE_NAME].value,
            "en",
        )
        self.assertEqual(self.client.session.get("django_language"), "en")
        html = resp.content.decode("utf-8")
        self.assertIn("Appearance & System Settings", html)
        self.assertIn("Theme Gallery", html)
        self.assertIn("Display Mode", html)
        self.assertIn("Motion Effects", html)
        self.assertIn("Language", html)

        # Ticket list in English translates status/category/priority and preserves user title
        list_resp = self.client.get(reverse("tickets:list"))
        self.assertEqual(list_resp.status_code, 200)
        list_html = list_resp.content.decode("utf-8")
        self.assertIn("My Tickets", list_html)
        self.assertIn("Pending", list_html)
        self.assertIn("Log Out", list_html)
        self.assertIn(user_title, list_html)

        # Home Hero Banner has seasonal background + canvas + translated labels
        home_resp = self.client.get(reverse("tickets:home"))
        self.assertEqual(home_resp.status_code, 200)
        home_html = home_resp.content.decode("utf-8")
        self.assertIn('class="hero-season-bg"', home_html)
        self.assertIn('data-season-canvas="hero"', home_html)
        self.assertIn("NETWORK SUPPORT CENTER", home_html)
        self.assertIn("Recent Tickets", home_html)

        # JavaScriptCatalog serves English translations
        js_resp = self.client.get(reverse("javascript-catalog"))
        self.assertEqual(js_resp.status_code, 200)
        js_body = js_resp.content.decode("utf-8")
        self.assertIn("Select room", js_body)
        self.assertIn("Close Helpdesk Assistant", js_body)

        # Model labels & TicketForm translate under English activation
        with translation.override("en"):
            self.assertEqual(ticket.status_label, "Pending")
            self.assertEqual(ticket.priority_label, "Normal")
            form = TicketForm()
            self.assertEqual(str(form.fields["title"].label), "Incident Title")

        # Switch back to Vietnamese
        vi_resp = self.client.post(
            reverse("set_language"),
            {"language": "vi", "next": reverse("settings")},
            follow=True,
        )
        self.assertEqual(vi_resp.status_code, 200)
        self.assertIn("Cài đặt giao diện", vi_resp.content.decode("utf-8"))

    def test_unauthenticated_language_switch_on_login(self):
        resp = self.client.post(
            reverse("set_language"),
            {"language": "en", "next": reverse("accounts:login")},
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn("Sign In", resp.content.decode("utf-8"))

    def test_save_and_reset_appearance_cookies_and_session(self):
        self.client.force_login(self.user)
        resp = self.client.post(
            reverse("settings"),
            {
                "action": "save_appearance",
                "season": "autumn",
                "theme": "dark",
                "motion": "off",
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.cookies["helpdesk_season"].value, "autumn")
        self.assertEqual(resp.cookies["helpdesk_theme"].value, "dark")
        self.assertEqual(resp.cookies["helpdesk_motion"].value, "off")
        self.assertEqual(self.client.session.get("helpdesk_season"), "autumn")

        reset_resp = self.client.post(
            reverse("settings"),
            {"action": "reset_appearance"},
        )
        self.assertEqual(reset_resp.status_code, 302)
        self.assertEqual(reset_resp.cookies["helpdesk_season"].value, "summer")
        self.assertEqual(reset_resp.cookies["helpdesk_theme"].value, "light")
        self.assertEqual(reset_resp.cookies["helpdesk_motion"].value, "on")

    def test_classic_theme_and_auth_pages_sync(self):
        self.client.force_login(self.user)
        resp = self.client.post(
            reverse("settings"),
            {
                "action": "save_appearance",
                "season": "classic",
                "theme": "dark",
                "motion": "off",
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.cookies["helpdesk_season"].value, "classic")

        # Unauthenticated login & register pages still include the head bootstrap & seasonal static CSS vars
        self.client.logout()
        for route in ("accounts:login", "accounts:register"):
            auth_resp = self.client.get(reverse(route))
            self.assertEqual(auth_resp.status_code, 200)
            auth_html = auth_resp.content.decode("utf-8")
            self.assertIn("--bg-spring:", auth_html)
            self.assertIn("--bg-summer:", auth_html)
            self.assertIn("--bg-autumn:", auth_html)
            self.assertIn("--bg-winter:", auth_html)
            self.assertIn("--bg-usagi:", auth_html)
            self.assertIn("themes-4seasons.css", auth_html)
            self.assertIn("theme-customizer.js", auth_html)
            self.assertIn('class="auth-season-bg"', auth_html)
            self.assertIn('data-season-canvas="auth"', auth_html)

    def test_usagi_theme_persistence_and_translation(self):
        self.client.force_login(self.user)
        resp = self.client.post(
            reverse("settings"),
            {
                "action": "save_appearance",
                "season": "usagi",
                "theme": "light",
                "motion": "on",
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.cookies["helpdesk_season"].value, "usagi")
        self.assertEqual(self.client.session.get("helpdesk_season"), "usagi")

        home_html = self.client.get(reverse("tickets:home")).content.decode("utf-8")
        self.assertIn("usagi-hero-mascot", home_html)
        self.assertIn("usagi-sidebar-mascot", home_html)
        self.assertIn("usagi.png", home_html)

        en_resp = self.client.post(
            reverse("set_language"),
            {"language": "en", "next": reverse("settings")},
            follow=True,
        )
        self.assertEqual(en_resp.status_code, 200)
        en_settings_html = en_resp.content.decode("utf-8")
        self.assertIn("Usagi Theme", en_settings_html)
        self.assertIn("Warm honey cream, cute & cozy.", en_settings_html)
