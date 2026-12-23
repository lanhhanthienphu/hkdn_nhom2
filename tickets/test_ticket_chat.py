import json

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import Role
from .models import Ticket, TicketChatMessage

User = get_user_model()


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TicketChatTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user_role, _ = Role.objects.get_or_create(name='user')
        cls.tech_role, _ = Role.objects.get_or_create(name='technician')
        cls.admin_role, _ = Role.objects.get_or_create(name='admin')

        cls.reporter = User.objects.create_user(username='chat_reporter', password='Pass!12345')
        cls.reporter.profile.role = cls.user_role
        cls.reporter.profile.save(update_fields=['role'])

        cls.other_user = User.objects.create_user(username='chat_other_user', password='Pass!12345')
        cls.other_user.profile.role = cls.user_role
        cls.other_user.profile.save(update_fields=['role'])

        cls.tech_assigned = User.objects.create_user(
            username='chat_tech_1',
            password='Pass!12345',
            first_name='Tech',
            last_name='One',
        )
        cls.tech_assigned.profile.role = cls.tech_role
        cls.tech_assigned.profile.save(update_fields=['role'])

        cls.tech_other = User.objects.create_user(
            username='chat_tech_2',
            password='Pass!12345',
            first_name='Tech',
            last_name='Two',
        )
        cls.tech_other.profile.role = cls.tech_role
        cls.tech_other.profile.save(update_fields=['role'])

        cls.admin_user = User.objects.create_user(username='chat_admin', password='Pass!12345', is_staff=True)
        cls.admin_user.profile.role = cls.admin_role
        cls.admin_user.profile.save(update_fields=['role'])

    def _create_ticket(self, assigned_to=None, status='new'):
        return Ticket.objects.create(
            title='Lỗi kết nối Wi-Fi phòng B201',
            category='network',
            priority='normal',
            location='Phòng B201',
            description='Không thể truy cập mạng nội bộ.',
            created_by=self.reporter,
            assigned_to=assigned_to,
            status=status,
        )

    def test_unassigned_ticket_hides_chat_and_denies_api(self):
        ticket = self._create_ticket(assigned_to=None, status='new')
        self.client.force_login(self.reporter)

        detail_resp = self.client.get(reverse('tickets:detail', args=[ticket.pk]))
        self.assertEqual(detail_resp.status_code, 200)
        self.assertNotContains(detail_resp, 'data-ticket-chat-open')

        msg_url = reverse('tickets:chat_messages', args=[ticket.pk])
        self.assertEqual(self.client.get(msg_url).status_code, 403)
        self.assertEqual(
            self.client.post(msg_url, data=json.dumps({'content': 'Xin chào'}), content_type='application/json').status_code,
            403,
        )

    def test_reporter_and_assigned_technician_can_chat_and_persist_history(self):
        ticket = self._create_ticket(assigned_to=self.tech_assigned, status='in_progress')
        msg_url = reverse('tickets:chat_messages', args=[ticket.pk])
        read_url = reverse('tickets:chat_mark_read', args=[ticket.pk])

        # Reporter sees chat button labeled for assigned technician
        self.client.force_login(self.reporter)
        detail_resp = self.client.get(reverse('tickets:detail', args=[ticket.pk]))
        self.assertEqual(detail_resp.status_code, 200)
        self.assertContains(detail_resp, 'Chat với kỹ thuật viên phụ trách')

        # Reporter sends a message
        send_resp = self.client.post(
            msg_url,
            data=json.dumps({'content': 'Em bị mất mạng ở máy bàn 03.'}),
            content_type='application/json',
        )
        self.assertEqual(send_resp.status_code, 201)
        payload = send_resp.json()
        self.assertEqual(payload['message']['content'], 'Em bị mất mạng ở máy bàn 03.')
        self.assertTrue(payload['message']['is_mine'])
        self.assertEqual(TicketChatMessage.objects.filter(ticket=ticket).count(), 1)

        # Assigned technician sees chat button labeled for ticket creator & fetches unread
        self.client.force_login(self.tech_assigned)
        tech_detail = self.client.get(reverse('tickets:detail', args=[ticket.pk]))
        self.assertEqual(tech_detail.status_code, 200)
        self.assertContains(tech_detail, 'Chat với người tạo phiếu')
        tech_get = self.client.get(msg_url)
        self.assertEqual(tech_get.status_code, 200)
        tech_data = tech_get.json()
        self.assertEqual(tech_data['partner']['role_label'], 'Người tạo phiếu')
        self.assertEqual(len(tech_data['messages']), 1)
        self.assertFalse(tech_data['messages'][0]['is_mine'])
        self.assertEqual(tech_data['unread_count'], 1)

        tech_reply = self.client.post(
            msg_url,
            data=json.dumps({'content': 'Anh đang kiểm tra switch tầng 2 nhé.'}),
            content_type='application/json',
        )
        self.assertEqual(tech_reply.status_code, 201)

        # Reporter polls after_id=0 and marks read
        self.client.force_login(self.reporter)
        rep_get = self.client.get(msg_url + '?after_id=0')
        self.assertEqual(rep_get.status_code, 200)
        self.assertEqual(len(rep_get.json()['messages']), 2)
        self.assertEqual(rep_get.json()['unread_count'], 1)

        mark_resp = self.client.post(read_url)
        self.assertEqual(mark_resp.status_code, 200)
        self.assertEqual(mark_resp.json()['unread_count'], 0)

    def test_other_users_other_technicians_and_unassigned_admin_are_denied(self):
        ticket = self._create_ticket(assigned_to=self.tech_assigned, status='in_progress')
        msg_url = reverse('tickets:chat_messages', args=[ticket.pk])
        read_url = reverse('tickets:chat_mark_read', args=[ticket.pk])

        for unauthorized in (self.other_user, self.tech_other, self.admin_user):
            self.client.force_login(unauthorized)
            with self.subTest(user=unauthorized.username):
                self.assertEqual(self.client.get(msg_url).status_code, 403)
                self.assertEqual(
                    self.client.post(msg_url, data=json.dumps({'content': 'Truy cập trái phép'}), content_type='application/json').status_code,
                    403,
                )
                self.assertEqual(self.client.post(read_url).status_code, 403)

    def test_reassignment_updates_chat_permissions_immediately(self):
        ticket = self._create_ticket(assigned_to=self.tech_assigned, status='in_progress')
        msg_url = reverse('tickets:chat_messages', args=[ticket.pk])

        self.client.force_login(self.tech_assigned)
        self.assertEqual(self.client.get(msg_url).status_code, 200)

        # Reassign ticket to tech_other
        ticket.assign_technician(self.tech_other, by=self.admin_user)

        # Previous technician loses access immediately
        self.client.force_login(self.tech_assigned)
        self.assertEqual(self.client.get(msg_url).status_code, 403)
        self.assertEqual(
            self.client.post(msg_url, data=json.dumps({'content': 'Tin nhắn cũ'}), content_type='application/json').status_code,
            403,
        )

        # New technician gains access immediately
        self.client.force_login(self.tech_other)
        self.assertEqual(self.client.get(msg_url).status_code, 200)
        self.assertEqual(
            self.client.post(msg_url, data=json.dumps({'content': 'Tôi vừa tiếp nhận phiếu.'}), content_type='application/json').status_code,
            201,
        )

    def test_closed_ticket_allows_reading_history_but_blocks_sending(self):
        ticket = self._create_ticket(assigned_to=self.tech_assigned, status='closed')
        TicketChatMessage.objects.create(ticket=ticket, sender=self.reporter, content='Lịch sử trước khi đóng')
        msg_url = reverse('tickets:chat_messages', args=[ticket.pk])

        self.client.force_login(self.reporter)
        get_resp = self.client.get(msg_url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertTrue(get_resp.json()['is_closed'])
        self.assertEqual(len(get_resp.json()['messages']), 1)

        post_resp = self.client.post(
            msg_url,
            data=json.dumps({'content': 'Gửi sau khi đóng'}),
            content_type='application/json',
        )
        self.assertEqual(post_resp.status_code, 400)

    def test_admin_and_technician_cannot_edit_original_report_but_can_update_priority_and_status(self):
        ticket = self._create_ticket(assigned_to=None, status='new')
        edit_url = reverse('tickets:edit', args=[ticket.pk])
        priority_url = reverse('tickets:change_priority', args=[ticket.pk])

        # Neither admin nor technician can GET or POST edit original report
        for staff_user in (self.admin_user, self.tech_assigned):
            self.client.force_login(staff_user)
            with self.subTest(staff=staff_user.username):
                detail_resp = self.client.get(reverse('tickets:detail', args=[ticket.pk]))
                self.assertEqual(detail_resp.status_code, 200)
                self.assertFalse(detail_resp.context['can_edit'])
                self.assertNotContains(detail_resp, edit_url)
                self.assertEqual(self.client.get(edit_url).status_code, 403)
                self.assertEqual(
                    self.client.post(edit_url, {
                        'title': 'Tiêu đề bị sửa trái phép',
                        'category': 'network',
                        'priority': 'high',
                        'location': 'Phòng B201',
                        'description': 'Mô tả bị sửa trái phép bởi nhân viên kỹ thuật hoặc admin.',
                    }).status_code,
                    403,
                )

        ticket.refresh_from_db()
        self.assertEqual(ticket.title, 'Lỗi kết nối Wi-Fi phòng B201')

        # Creator CAN still edit when new and unassigned
        self.client.force_login(self.reporter)
        self.assertEqual(self.client.get(edit_url).status_code, 200)

        # Admin & Technician CAN update priority operationally
        self.client.force_login(self.tech_assigned)
        prio_resp = self.client.post(priority_url, {'priority': 'urgent', 'note': 'Ảnh hưởng nhiều máy'})
        self.assertEqual(prio_resp.status_code, 302)
        ticket.refresh_from_db()
        self.assertEqual(ticket.priority, 'urgent')

    def test_language_switch_translates_chat_and_error_messages(self):
        ticket = self._create_ticket(assigned_to=self.tech_assigned, status='in_progress')
        msg_url = reverse('tickets:chat_messages', args=[ticket.pk])

        # Switch to English
        self.client.force_login(self.tech_assigned)
        self.client.post(reverse('set_language'), {'language': 'en', 'next': reverse('tickets:detail', args=[ticket.pk])})
        en_detail = self.client.get(reverse('tickets:detail', args=[ticket.pk]))
        self.assertContains(en_detail, 'Chat with ticket creator')
        self.assertNotContains(en_detail, 'Chat với người tạo phiếu')

        # English error message on unauthorized access
        self.client.force_login(self.other_user)
        self.client.post(reverse('set_language'), {'language': 'en', 'next': '/'})
        en_err = self.client.get(msg_url)
        self.assertEqual(en_err.status_code, 403)
        self.assertEqual(en_err.json()['error'], "You do not have permission to access this ticket's chat.")

        # Switch back to Vietnamese
        self.client.force_login(self.tech_assigned)
        self.client.post(reverse('set_language'), {'language': 'vi', 'next': reverse('tickets:detail', args=[ticket.pk])})
        vi_detail = self.client.get(reverse('tickets:detail', args=[ticket.pk]))
        self.assertContains(vi_detail, 'Chat với người tạo phiếu')
