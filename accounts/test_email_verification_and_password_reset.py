import re

from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from .tokens import email_verification_token

User = get_user_model()
LOC_MEMORY_MAILERS = {'default': {'BACKEND': 'django.core.mail.backends.locmem.EmailBackend'}}
SITE = 'https://helpdesk.example.test'


@override_settings(
    HELPDESK_BASE_URL=SITE,
    MAILERS=LOC_MEMORY_MAILERS,
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
    EMAIL_VERIFICATION_RESEND_COOLDOWN=60,
)
class EmailVerificationTests(TestCase):
    def setUp(self):
        self.password = 'SecurePass!2026'
        self.existing_user = User.objects.create_user(
            username='existing-user',
            email='existing@ut.edu.vn',
            password=self.password,
        )

    def _extract_path(self, body, pattern):
        match = re.search(pattern, body)
        self.assertIsNotNone(match, f'Expected link matching {pattern} in:\n{body}')
        return match.group(0)

    def test_existing_and_superuser_accounts_default_to_verified(self):
        self.assertTrue(self.existing_user.profile.email_verified)
        superuser = User.objects.create_superuser(
            username='root-user', email='root@example.test', password=self.password,
        )
        superuser.profile.email_verified = False
        superuser.profile.save(update_fields=['email_verified'])
        # Superusers are never locked out even if profile flag is toggled.
        response = self.client.post(reverse('accounts:login'), {
            'username': superuser.username, 'password': self.password,
        })
        self.assertRedirects(response, reverse('tickets:home'))

    def test_full_registration_verification_and_login_flow(self):
        target = '/tickets/new/?location=A.201&category=network'
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse('accounts:register'), {
                'username': 'student01',
                'email': 'Student01@UT.EDU.VN',
                'password1': self.password,
                'password2': self.password,
                'next': target,
            })
        self.assertEqual(response.status_code, 302)
        self.assertNotIn('_auth_user_id', self.client.session)

        user = User.objects.get(username='student01')
        self.assertEqual(user.email, 'student01@ut.edu.vn')
        self.assertFalse(user.profile.email_verified)
        self.assertIsNone(user.profile.email_verified_at)

        # Verification email sent after commit with HTML alternative and trusted origin.
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertEqual(sent.to, ['student01@ut.edu.vn'])
        self.assertIn('Xác thực địa chỉ email', sent.subject)
        self.assertEqual(len(sent.alternatives), 1)
        self.assertEqual(sent.alternatives[0][1], 'text/html')
        self.assertIn(SITE + '/accounts/verify-email/', sent.body)

        # Unverified user is blocked from logging in and shown resend option.
        blocked = self.client.post(reverse('accounts:login'), {
            'username': 'student01', 'password': self.password,
        })
        self.assertEqual(blocked.status_code, 200)
        self.assertContains(blocked, 'Email của bạn chưa được xác thực')
        self.assertContains(blocked, reverse('accounts:verify_email_resend'))
        self.assertNotIn('_auth_user_id', self.client.session)

        # Follow verification link from email (publicly allowed by LoginRequiredMiddleware).
        verify_url = self._extract_path(sent.body, r'/accounts/verify-email/[^\s]+')
        confirm = self.client.get(verify_url)
        self.assertEqual(confirm.status_code, 200)
        self.assertEqual(confirm.headers.get('Referrer-Policy'), 'no-referrer')
        self.assertContains(confirm, 'Email đã được xác thực')
        self.assertContains(confirm, 'next=/tickets/new/%3Flocation%3DA.201%26category%3Dnetwork')

        user.profile.refresh_from_db()
        self.assertTrue(user.profile.email_verified)
        self.assertIsNotNone(user.profile.email_verified_at)

        # Token is single-use: clicking the same link again is rejected.
        reused = self.client.get(verify_url)
        self.assertEqual(reused.status_code, 400)
        self.assertContains(reused, 'Liên kết không hợp lệ hoặc đã hết hạn', status_code=400)

        # Now user can log in and land on `next`.
        logged_in = self.client.post(reverse('accounts:login'), {
            'username': 'student01', 'password': self.password, 'next': target,
        })
        self.assertRedirects(logged_in, target)

    def test_duplicate_email_registration_is_rejected_case_insensitively(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse('accounts:register'), {
                'username': 'dup-user',
                'email': 'EXISTING@ut.edu.vn',
                'password1': self.password,
                'password2': self.password,
            })
        self.assertEqual(response.status_code, 200)
        self.assertIn('email', response.context['form'].errors)
        self.assertFalse(User.objects.filter(username='dup-user').exists())
        self.assertEqual(mail.outbox, [])

    def test_registration_rejects_external_or_spoofed_email_domains(self):
        disallowed_emails = (
            'outsider@gmail.com',
            'outsider@yahoo.com',
            'student@ut.vn',
            'student@fakeut.edu.vn',
            'student@sub.ut.edu.vn',
            'student@ut.edu.vn.evil.com',
        )
        for index, bad_email in enumerate(disallowed_emails):
            username = f'blocked-user-{index}'
            with self.subTest(email=bad_email):
                mail.outbox.clear()
                with self.captureOnCommitCallbacks(execute=True):
                    response = self.client.post(reverse('accounts:register'), {
                        'username': username,
                        'email': bad_email,
                        'password1': self.password,
                        'password2': self.password,
                    })
                self.assertEqual(response.status_code, 200)
                self.assertIn('email', response.context['form'].errors)
                self.assertContains(response, '@ut.edu.vn')
                self.assertFalse(User.objects.filter(username=username).exists())
                self.assertEqual(mail.outbox, [])

    def test_invalid_or_cross_purpose_verification_token_rejected(self):
        user = User.objects.create_user(
            username='unverified-u', email='unverified@example.test', password=self.password,
        )
        user.profile.email_verified = False
        user.profile.save(update_fields=['email_verified'])

        uid = urlsafe_base64_encode(force_bytes(user.pk))
        reset_token = default_token_generator.make_token(user)

        for bad_uid, bad_token in (
            (uid, reset_token),
            (uid, 'invalid-token'),
            ('not-a-valid-uid', email_verification_token.make_token(user)),
        ):
            with self.subTest(uid=bad_uid, token=bad_token):
                resp = self.client.get(reverse('accounts:verify_email_confirm', args=[bad_uid, bad_token]))
                self.assertEqual(resp.status_code, 400)
        user.profile.refresh_from_db()
        self.assertFalse(user.profile.email_verified)

    def test_resend_verification_email_anti_enumeration_and_cooldown(self):
        unverified = User.objects.create_user(
            username='pending-u', email='pending@example.test', password=self.password,
        )
        unverified.profile.email_verified = False
        unverified.profile.save(update_fields=['email_verified'])

        # 1. Resend for unverified user sends email.
        with self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(reverse('accounts:verify_email_resend'), {
                'email': 'pending@example.test',
            })
        self.assertRedirects(resp, reverse('accounts:verify_email_sent'))
        self.assertEqual(len(mail.outbox), 1)

        # 2. Immediate second request in same session hits cooldown.
        with self.captureOnCommitCallbacks(execute=True):
            throttled = self.client.post(reverse('accounts:verify_email_resend'), {
                'email': 'pending@example.test',
            })
        self.assertEqual(throttled.status_code, 200)
        self.assertContains(throttled, 'Vui lòng đợi')
        self.assertEqual(len(mail.outbox), 1)

        # 3. Unknown or already-verified email returns the same redirect without sending mail.
        mail.outbox.clear()
        with override_settings(EMAIL_VERIFICATION_RESEND_COOLDOWN=0):
            for addr in ('nobody@example.test', self.existing_user.email):
                with self.captureOnCommitCallbacks(execute=True):
                    neutral = self.client.post(reverse('accounts:verify_email_resend'), {'email': addr})
                self.assertRedirects(neutral, reverse('accounts:verify_email_sent'))
        self.assertEqual(mail.outbox, [])

    def test_inactive_user_cannot_verify_email(self):
        user = User.objects.create_user(
            username='disabled-u', email='disabled@example.test', password=self.password, is_active=False,
        )
        user.profile.email_verified = False
        user.profile.save(update_fields=['email_verified'])
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = email_verification_token.make_token(user)
        resp = self.client.get(reverse('accounts:verify_email_confirm', args=[uid, token]))
        self.assertEqual(resp.status_code, 400)


@override_settings(
    HELPDESK_BASE_URL=SITE,
    MAILERS=LOC_MEMORY_MAILERS,
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
)
class PasswordResetTests(TestCase):
    def setUp(self):
        self.old_password = 'OldPassword!2026'
        self.new_password = 'NewPassword!9876'
        self.user = User.objects.create_user(
            username='reset-user',
            email='reset-user@example.test',
            password=self.old_password,
        )

    def _extract_reset_path(self, body):
        match = re.search(r'/accounts/reset/[^\s]+', body)
        self.assertIsNotNone(match, f'Expected password reset link in:\n{body}')
        return match.group(0)

    def test_password_reset_pages_accessible_without_login(self):
        login_page = self.client.get(reverse('accounts:login'))
        self.assertContains(login_page, reverse('accounts:password_reset'))

        reset_page = self.client.get(reverse('accounts:password_reset'))
        self.assertEqual(reset_page.status_code, 200)
        self.assertContains(reset_page, 'Quên mật khẩu')

    def test_password_reset_full_flow_and_trusted_origin(self):
        # Untrusted HTTP_HOST must not control the link domain in the email.
        with override_settings(ALLOWED_HOSTS=['evil.example.test', 'testserver']):
            resp = self.client.post(
                reverse('accounts:password_reset'),
                {'email': self.user.email},
                HTTP_HOST='evil.example.test',
            )
            self.assertRedirects(resp, reverse('accounts:password_reset_done'))
        self.assertEqual(len(mail.outbox), 1)

        sent = mail.outbox[0]
        self.assertEqual(sent.to, [self.user.email])
        self.assertIn('đặt lại mật khẩu', sent.subject.lower())
        self.assertEqual(len(sent.alternatives), 1)
        self.assertEqual(sent.alternatives[0][1], 'text/html')
        self.assertIn(SITE + '/accounts/reset/', sent.body)
        self.assertNotIn('evil.example.test', sent.body)

        # Follow link (Django redirects to set-password session URL).
        reset_path = self._extract_reset_path(sent.body)
        get_confirm = self.client.get(reset_path, follow=True)
        self.assertEqual(get_confirm.status_code, 200)
        self.assertContains(get_confirm, 'Đặt mật khẩu mới')

        # Submit new password to the current set-password URL.
        set_password_url = get_confirm.redirect_chain[-1][0]
        post_confirm = self.client.post(set_password_url, {
            'new_password1': self.new_password,
            'new_password2': self.new_password,
        })
        self.assertRedirects(post_confirm, reverse('accounts:password_reset_complete'))

        # Old password fails, new password succeeds.
        bad_login = self.client.post(reverse('accounts:login'), {
            'username': self.user.username, 'password': self.old_password,
        })
        self.assertEqual(bad_login.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)

        good_login = self.client.post(reverse('accounts:login'), {
            'username': self.user.username, 'password': self.new_password,
        })
        self.assertRedirects(good_login, reverse('tickets:home'))

        # Reusing the reset link now shows invalid/expired page.
        self.client.logout()
        reused = self.client.get(reset_path, follow=True)
        self.assertEqual(reused.status_code, 200)
        self.assertContains(reused, 'Liên kết đặt lại mật khẩu đã hết hạn')

    def test_password_reset_for_unverified_user_verifies_email(self):
        unverified = User.objects.create_user(
            username='unverified-reset',
            email='unverified-reset@example.test',
            password=self.old_password,
        )
        unverified.profile.email_verified = False
        unverified.profile.save(update_fields=['email_verified'])

        self.client.post(reverse('accounts:password_reset'), {'email': unverified.email})
        self.assertEqual(len(mail.outbox), 1)
        reset_path = self._extract_reset_path(mail.outbox[0].body)
        get_confirm = self.client.get(reset_path, follow=True)
        set_password_url = get_confirm.redirect_chain[-1][0]
        resp = self.client.post(set_password_url, {
            'new_password1': self.new_password,
            'new_password2': self.new_password,
        })
        self.assertRedirects(resp, reverse('accounts:password_reset_complete'))

        unverified.profile.refresh_from_db()
        self.assertTrue(unverified.profile.email_verified)
        self.assertIsNotNone(unverified.profile.email_verified_at)

        login_resp = self.client.post(reverse('accounts:login'), {
            'username': unverified.username, 'password': self.new_password,
        })
        self.assertRedirects(login_resp, reverse('tickets:home'))

    def test_unknown_email_does_not_leak_existence(self):
        resp = self.client.post(reverse('accounts:password_reset'), {'email': 'no-such-user@example.test'})
        self.assertRedirects(resp, reverse('accounts:password_reset_done'))
        self.assertEqual(mail.outbox, [])

    def test_verification_token_cannot_be_used_for_password_reset(self):
        uid = urlsafe_base64_encode(force_bytes(self.user.pk))
        verify_tok = email_verification_token.make_token(self.user)
        resp = self.client.get(reverse('accounts:password_reset_confirm', args=[uid, verify_tok]), follow=True)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Liên kết đặt lại mật khẩu đã hết hạn')

    def test_password_reset_confirm_i18n_vi_and_en(self):
        self.client.post(reverse('accounts:password_reset'), {'email': self.user.email})
        reset_path = self._extract_reset_path(mail.outbox[0].body)
        set_pw_resp = self.client.get(reset_path, follow=True)
        set_pw_url = set_pw_resp.redirect_chain[-1][0]

        # VI mode: 100% Vietnamese, including aside.auth-intro, help_text, and MinimumLengthValidator error
        self.assertNotContains(set_pw_resp, 'UTH ENTERPRISE IT SERVICE DESK')
        self.assertContains(set_pw_resp, 'Đặt mật khẩu mới')
        self.assertContains(set_pw_resp, 'Mật khẩu của bạn phải chứa ít nhất 8 ký tự.')

        bad_vi = self.client.post(set_pw_url, {'new_password1': 'abc', 'new_password2': 'abc'})
        self.assertEqual(bad_vi.status_code, 200)
        self.assertContains(bad_vi, 'Mật khẩu này quá ngắn. Mật khẩu phải chứa ít nhất 8 ký tự.')
        self.assertNotContains(bad_vi, 'This password is too short')

        # EN mode: English UI and English validation message
        self.client.post(reverse('set_language'), {'language': 'en', 'next': set_pw_url})
        en_resp = self.client.get(set_pw_url)
        self.assertContains(en_resp, 'Set new password')
        self.assertContains(en_resp, 'UTH ENTERPRISE IT SERVICE DESK')
        bad_en = self.client.post(set_pw_url, {'new_password1': 'abc', 'new_password2': 'abc'})
        self.assertContains(bad_en, 'This password is too short. It must contain at least 8 characters.')
