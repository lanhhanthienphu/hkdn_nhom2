from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import IntegrityError, close_old_connections, connections, transaction
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from accounts.models import Role
from .attachment_services import create_ticket_with_attachment
from .incident_keys import incident_key
from .incidents import follow_existing_incident
from .models import Attachment, Comment, IncidentGroup, IncidentSubscription, Ticket, TicketHistory


@override_settings(
    FRONTEND_DEMO_ENABLED=None, HELPDESK_BASE_URL='https://helpdesk.example.test',
    MAILERS={'default': {'BACKEND': 'django.core.mail.backends.locmem.EmailBackend'}},
)
class IncidentGroupingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.owner = User.objects.create_user(username='incident-owner', email='owner@example.test')
        cls.follower = User.objects.create_user(username='incident-follower', email='follower@example.test')
        cls.stranger = User.objects.create_user(username='incident-stranger', email='stranger@example.test')
        cls.admin = User.objects.create_superuser(username='incident-admin', email='admin@example.test')
        cls.tech = User.objects.create_user(username='incident-tech', email='tech@example.test')
        cls.tech.profile.role = Role.objects.get(name='technician')
        cls.tech.profile.save()

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.files_root = Path(directory.name)
        setting = override_settings(PRIVATE_ATTACHMENT_ROOT=self.files_root)
        setting.enable()
        self.addCleanup(setting.disable)
        self.data = {
            'title': 'PRIVATE_REPORTER_TITLE', 'category': 'network', 'location': 'Cơ sở 1 · Tòa A · A101',
            'priority': 'normal', 'description': 'PRIVATE_DESCRIPTION and personal device information.',
        }

    def create(self, author=None, **changes):
        return create_ticket_with_attachment(author=author or self.owner, data={**self.data, **changes})

    def follow(self, user=None):
        return follow_existing_incident(user=user or self.follower, category=self.data['category'], location=self.data['location'])

    def progress_url(self, ticket):
        return reverse('tickets:progress', args=[ticket.pk])

    def test_first_report_creates_representative_and_owner_subscription(self):
        ticket = self.create()
        self.assertEqual(Ticket.objects.count(), 1)
        self.assertEqual(ticket.incident_group.active_key, incident_key(ticket.category, ticket.location))
        self.assertEqual(ticket.incident_group.subscriptions.get().user, self.owner)

    def test_duplicate_post_redirects_to_progress_without_new_ticket_or_file(self):
        ticket = self.create()
        self.client.force_login(self.follower)
        response = self.client.post(reverse('tickets:create'), {
            **self.data, 'title': 'Khác tiêu đề vẫn cùng sự cố',
            'attachment': SimpleUploadedFile('extra.log', b'additional private bytes'),
        })
        self.assertRedirects(response, self.progress_url(ticket))
        self.assertEqual(Ticket.all_objects.count(), 1)
        self.assertEqual(TicketHistory.objects.count(), 1)
        self.assertFalse(Attachment.objects.exists())
        self.assertFalse(any(path.is_file() for path in self.files_root.rglob('*')))
        self.assertEqual(ticket.incident_group.subscriptions.count(), 2)

    def test_repeated_submissions_are_idempotent(self):
        ticket = self.create()
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            for _ in range(3):
                duplicate = self.create(self.follower)
                self.assertEqual(duplicate.pk, ticket.pk)
                self.assertTrue(duplicate.incident_duplicate)
        self.assertEqual(len(callbacks), 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(IncidentSubscription.objects.count(), 2)

    def test_location_normalization_handles_case_and_whitespace(self):
        ticket = self.create()
        duplicate = self.create(self.follower, location='  CƠ SỞ 1  · TÒA A · A101 ')
        self.assertEqual(duplicate.pk, ticket.pk)

    def test_different_campuses_or_categories_are_separate_incidents(self):
        self.create()
        self.create(self.follower, location='Cơ sở 2 · Tòa A · A101')
        self.create(self.follower, category='printer')
        self.assertEqual(Ticket.objects.count(), 3)

    def test_resolved_or_closed_releases_slot_but_keeps_followers(self):
        for status in ('resolved', 'closed'):
            with self.subTest(status=status):
                ticket = self.create()
                self.follow()
                ticket.change_status(status, by=self.admin)
                ticket.incident_group.refresh_from_db()
                self.assertIsNone(ticket.incident_group.active_key)
                replacement = self.create(self.stranger)
                self.assertNotEqual(replacement.pk, ticket.pk)
                self.assertEqual(ticket.incident_group.subscriptions.count(), 2)
                replacement.change_status('closed', by=self.admin)

    def test_active_key_has_database_uniqueness_constraint(self):
        ticket = self.create()
        with self.assertRaises(IntegrityError), transaction.atomic():
            IncidentGroup.objects.create(active_key=ticket.incident_group.active_key)

    def test_reopening_old_incident_cannot_collide_with_new_representative(self):
        old = self.create()
        old.change_status('resolved', by=self.admin)
        self.create(self.stranger)
        with self.assertRaises(ValidationError):
            old.change_status('new', by=self.admin)
        old.refresh_from_db()
        self.assertEqual(old.status, 'resolved')

    def test_relocating_representative_updates_identity_and_releases_old_location(self):
        ticket = self.create()
        ticket.update_details(data={'location': 'Cơ sở 1 · Tòa B · B101'}, by=self.owner)
        new_at_old_location = self.create(self.stranger)
        self.assertNotEqual(ticket.pk, new_at_old_location.pk)
        duplicate = self.create(self.follower, location='Cơ sở 1 · Tòa B · B101')
        self.assertEqual(duplicate.pk, ticket.pk)

    def test_lookup_is_advisory_and_does_not_subscribe_or_expose_private_data(self):
        ticket = self.create()
        self.client.force_login(self.follower)
        response = self.client.get(reverse('tickets:incident_check'), self.data)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['duplicate'])
        self.assertIn('đang chờ xử lý', response.json()['message'])
        self.assertNotContains(response, 'PRIVATE_')
        self.assertNotContains(response, self.owner.email)
        self.assertEqual(IncidentSubscription.objects.count(), 1)
        ticket.assign_technician(self.tech, by=self.admin)
        response = self.client.get(reverse('tickets:incident_check'), self.data)
        self.assertIn('đang được xử lý', response.json()['message'])

    def test_create_form_has_separate_create_and_follow_controls(self):
        self.client.force_login(self.follower)
        response = self.client.get(reverse('tickets:create'))
        self.assertContains(response, 'data-incident-create-fields')
        self.assertContains(response, 'data-incident-checking role="status" hidden')
        self.assertContains(response, 'data-incident-follow formaction="' + reverse('tickets:incident_follow') + '" formnovalidate disabled')

        html = response.content.decode()
        create_fields = html.split('data-incident-create-fields>', 1)[1].split('</fieldset>', 1)[0]
        for control in ('name="description"', 'name="attachment"', 'data-submit-button'):
            self.assertIn(control, create_fields)
        # The ordinary submit button must precede the initially disabled follow
        # button, so pressing Enter in a normal form still submits a ticket.
        self.assertLess(html.index('data-submit-button'), html.index('data-incident-follow'))

    def test_lookup_stops_blocking_after_representative_is_resolved(self):
        ticket = self.create()
        self.client.force_login(self.follower)
        response = self.client.get(reverse('tickets:incident_check'), self.data)
        self.assertTrue(response.json()['duplicate'])
        ticket.change_status('resolved', by=self.admin)
        response = self.client.get(reverse('tickets:incident_check'), self.data)
        self.assertEqual(response.json(), {'duplicate': False})

    def test_follow_button_does_not_require_title_description_or_attachment(self):
        ticket = self.create()
        self.client.force_login(self.follower)
        response = self.client.post(reverse('tickets:incident_follow'), {
            'category': ticket.category, 'location': ticket.location,
        })
        self.assertRedirects(response, self.progress_url(ticket))
        self.assertEqual(Ticket.objects.count(), 1)

    def test_follow_finished_incident_creates_no_empty_group_or_subscription(self):
        ticket = self.create()
        ticket.change_status('closed', by=self.admin)
        self.assertIsNone(self.follow())
        self.assertEqual(IncidentGroup.objects.count(), 1)
        self.assertEqual(IncidentSubscription.objects.count(), 1)

    def test_invalid_follow_and_lookup_cannot_subscribe(self):
        self.create()
        self.client.force_login(self.follower)
        data = {'category': 'network', 'location': self.data['location'], 'building': '999999'}
        self.assertEqual(self.client.get(reverse('tickets:incident_check'), data).status_code, 400)
        self.client.post(reverse('tickets:incident_follow'), data)
        self.assertEqual(IncidentSubscription.objects.count(), 1)

    def test_follow_is_csrf_protected(self):
        from django.test import Client
        self.create()
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.follower)
        self.assertEqual(client.post(reverse('tickets:incident_follow'), self.data).status_code, 403)

    def test_only_authenticated_subscribers_or_original_ticket_viewers_can_view_progress(self):
        ticket = self.create()
        self.assertEqual(self.client.get(self.progress_url(ticket)).status_code, 302)
        self.client.force_login(self.stranger)
        self.assertEqual(self.client.get(self.progress_url(ticket)).status_code, 404)
        self.follow(self.stranger)
        self.assertEqual(self.client.get(self.progress_url(ticket)).status_code, 200)

    def test_shared_progress_hides_reporter_identity_files_comments_and_history_notes(self):
        ticket = self.create(attachment=SimpleUploadedFile('secret.log', b'PRIVATE_FILE'))
        Comment.objects.create(ticket=ticket, user=self.owner, content='PRIVATE_COMMENT')
        ticket.change_status('in_progress', by=self.admin, note='PRIVATE_HISTORY_NOTE')
        self.follow()
        self.client.force_login(self.follower)
        response = self.client.get(self.progress_url(ticket))
        self.assertContains(response, 'Đang xử lý')
        for secret in ('PRIVATE_', self.owner.username, self.owner.email, 'secret.log'):
            self.assertNotContains(response, secret)
        attachment = ticket.attachments.get()
        self.assertEqual(self.client.get(reverse('tickets:attachment_download', args=[ticket.pk, attachment.pk])).status_code, 404)
        self.assertRedirects(self.client.get(reverse('tickets:detail', args=[ticket.pk])), self.progress_url(ticket))

    def test_follower_cannot_edit_comment_delete_assign_or_change_shared_status(self):
        ticket = self.create()
        self.follow()
        self.client.force_login(self.follower)
        self.client.post(reverse('tickets:detail', args=[ticket.pk]), {'content': 'Không được tạo phản hồi bí mật.'})
        self.assertFalse(Comment.objects.exists())
        self.assertEqual(self.client.get(reverse('tickets:edit', args=[ticket.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('tickets:delete', args=[ticket.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('tickets:change_status', args=[ticket.pk]), {'status': 'closed'}).status_code, 403)
        self.assertEqual(self.client.post(reverse('tickets:assign', args=[ticket.pk]), {'assigned_to': self.tech.pk}).status_code, 403)

    def test_shared_representative_cannot_be_deleted_edited_or_closed_by_original_reporter(self):
        ticket = self.create()
        self.follow()
        self.client.force_login(self.owner)
        self.assertFalse(ticket.can_edit(self.owner))
        self.assertFalse(ticket.can_delete(self.owner))
        self.assertEqual(self.client.post(reverse('tickets:change_status', args=[ticket.pk]), {'status': 'closed'}).status_code, 403)
        self.assertEqual(self.client.post(reverse('tickets:delete', args=[ticket.pk])).status_code, 403)

    def test_followed_list_has_link_without_private_reporter_title(self):
        ticket = self.create()
        self.follow()
        self.client.force_login(self.follower)
        response = self.client.get(reverse('tickets:list'))
        self.assertContains(response, self.progress_url(ticket))
        self.assertNotContains(response, 'PRIVATE_REPORTER_TITLE')
        self.assertEqual(list(response.context['page_obj']), [])

    def test_assignment_resolution_and_closure_notify_followers_after_commit(self):
        ticket = self.create()
        self.follow()
        with self.captureOnCommitCallbacks(execute=True):
            ticket.assign_technician(self.tech, by=self.admin)
            ticket.change_status('resolved', by=self.admin)
            ticket.change_status('closed', by=self.admin)
        follower_mail = [message for message in mail.outbox if message.to == [self.follower.email]]
        self.assertEqual(len(follower_mail), 3)
        for message in follower_mail:
            self.assertIn(self.progress_url(ticket), message.body)
            self.assertNotIn('PRIVATE_', message.body)
        self.assertIn('Đã đóng', follower_mail[-1].body)
        owner_mail = [message for message in mail.outbox if message.to == [self.owner.email]]
        self.assertEqual(len(owner_mail), 3)
        self.assertTrue(any('Đang xử lý' in message.body for message in owner_mail))
        self.assertTrue(any('Đã đóng' in message.body for message in owner_mail))

    def test_plain_model_save_also_updates_group_and_sends_progress(self):
        ticket = self.create()
        self.follow()
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            ticket.status = 'closed'
            ticket.save(update_fields=['status'])
        self.assertEqual(len(callbacks), 2)
        ticket.incident_group.refresh_from_db()
        self.assertIsNone(ticket.incident_group.active_key)

    def test_progress_email_failure_does_not_rollback_status(self):
        ticket = self.create()
        self.follow()
        with override_settings(MAILERS={'default': {'BACKEND': 'notifications.tests.FailingEmailBackend'}}):
            with self.captureOnCommitCallbacks(execute=True):
                ticket.change_status('in_progress', by=self.admin)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, 'in_progress')

    def test_rollback_discards_follower_notification_and_status_change(self):
        ticket = self.create()
        self.follow()
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            try:
                with transaction.atomic():
                    ticket.change_status('closed', by=self.admin)
                    raise RuntimeError('rollback')
            except RuntimeError:
                pass
        self.assertEqual(callbacks, [])
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, 'new')

    def test_existing_duplicate_rows_are_archived_and_authors_follow_working_representative(self):
        waiting = Ticket.objects.create(**self.data, created_by=self.owner)
        working = Ticket.objects.create(**self.data, status='in_progress', created_by=self.follower)
        duplicate = self.create(self.stranger)
        self.assertEqual(duplicate.pk, working.pk)
        self.assertEqual(Ticket.objects.count(), 1)
        self.assertEqual(Ticket.all_objects.count(), 2)
        waiting.refresh_from_db()
        self.assertEqual(waiting.duplicate_of_id, working.pk)
        self.assertEqual(IncidentSubscription.objects.count(), 3)
        self.client.force_login(self.owner)
        self.assertRedirects(self.client.get(reverse('tickets:detail', args=[waiting.pk])), self.progress_url(working))

    def test_group_command_defaults_to_preview_and_is_idempotent_when_applied(self):
        first = Ticket.objects.create(**self.data, created_by=self.owner)
        Ticket.objects.create(**self.data, created_by=self.follower)
        output = StringIO()
        call_command('group_open_incidents', stdout=output)
        self.assertIn('Chưa thay đổi dữ liệu', output.getvalue())
        self.assertEqual(Ticket.objects.count(), 2)
        call_command('group_open_incidents', apply=True, stdout=StringIO())
        call_command('group_open_incidents', apply=True, stdout=StringIO())
        self.assertEqual(Ticket.objects.get().pk, first.pk)
        self.assertEqual(Ticket.all_objects.count(), 2)
        self.assertEqual(IncidentSubscription.objects.count(), 2)

    def test_admin_form_rejects_duplicate_new_ticket(self):
        from .admin import TicketAdminForm
        self.create()
        form = TicketAdminForm(data={**self.data, 'created_by': self.admin.pk, 'status': 'new'})
        self.assertFalse(form.is_valid())
        self.assertIn('phiếu đại diện', str(form.non_field_errors()))


@override_settings(FRONTEND_DEMO_ENABLED=None)
class ConcurrentIncidentTests(TransactionTestCase):
    def test_simultaneous_reports_cannot_create_two_representatives(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        User = get_user_model()
        users = [User.objects.create_user(username=f'simultaneous-{i}') for i in range(2)]
        clients = [Client(), Client()]
        for client, user in zip(clients, users):
            client.force_login(user)
        data = {'title': 'Sự cố Wi-Fi đồng thời', 'category': 'network', 'location': 'A101',
                'priority': 'normal', 'description': 'Cả lớp mất Wi-Fi từ đầu giờ, đã thử kết nối lại.'}
        barrier = Barrier(2)

        def submit(client):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return client.post(reverse('tickets:create'), data).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(executor.map(submit, clients))
        self.assertTrue(all(status in (200, 302) for status in responses))
        # SQLite can ask a busy writer to retry. A retry must join the existing
        # incident, never create a second ticket, and both users can follow it.
        for client in clients:
            self.assertEqual(client.post(reverse('tickets:create'), data).status_code, 302)
        self.assertEqual(Ticket.all_objects.count(), 1)
        self.assertEqual(IncidentGroup.objects.count(), 1)
        self.assertEqual(IncidentSubscription.objects.count(), 2)
