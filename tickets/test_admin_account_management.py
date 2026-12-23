from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import Role

User = get_user_model()


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class AdminAccountManagementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user_role, _ = Role.objects.get_or_create(name='user')
        cls.tech_role, _ = Role.objects.get_or_create(name='technician')
        cls.admin_role, _ = Role.objects.get_or_create(name='admin')

        cls.admin_user = User.objects.create_user(
            username='helpdesk_admin',
            email='admin@ut.edu.vn',
            password='AdminPassword!123',
            first_name='Admin',
            last_name='Helpdesk',
            is_staff=True,
        )
        cls.admin_user.profile.role = cls.admin_role
        cls.admin_user.profile.save(update_fields=['role'])

        cls.superuser = User.objects.create_superuser(
            username='root_admin',
            email='root@ut.edu.vn',
            password='RootPassword!123',
        )

        cls.tech_user = User.objects.create_user(
            username='tech_one',
            email='tech1@ut.edu.vn',
            password='TechPassword!123',
        )
        cls.tech_user.profile.role = cls.tech_role
        cls.tech_user.profile.save(update_fields=['role'])

        cls.normal_user = User.objects.create_user(
            username='normal_one',
            email='user1@ut.edu.vn',
            password='UserPassword!123',
        )
        cls.normal_user.profile.role = cls.user_role
        cls.normal_user.profile.save(update_fields=['role'])

        cls.target_user = User.objects.create_user(
            username='target_member',
            email='target@ut.edu.vn',
            password='TargetPassword!123',
            first_name='Target',
            last_name='Member',
        )
        cls.target_user.profile.role = cls.user_role
        cls.target_user.profile.save(update_fields=['role'])

        cls.group = Group.objects.create(name='Support Tier 2')
        cls.permission = Permission.objects.filter(codename='view_ticket').first()

    def test_direct_url_access_control(self):
        urls = [
            reverse('tickets:management'),
            reverse('tickets:user_add'),
            reverse('tickets:user_edit', args=[self.target_user.pk]),
        ]
        for url in urls:
            with self.subTest(role='anonymous', url=url):
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 302)

        for actor in (self.normal_user, self.tech_user):
            self.client.force_login(actor)
            for url in urls:
                with self.subTest(role=actor.username, url=url):
                    resp = self.client.get(url)
                    self.assertEqual(resp.status_code, 403)

            post_urls = [
                reverse('tickets:user_toggle_active', args=[self.target_user.pk]),
                reverse('tickets:user_reset_password', args=[self.target_user.pk]),
                reverse('tickets:user_delete', args=[self.target_user.pk]),
            ]
            for url in post_urls:
                with self.subTest(role=actor.username, post_url=url):
                    resp = self.client.post(url)
                    self.assertEqual(resp.status_code, 403)

    def test_non_superuser_admin_cannot_manage_superuser(self):
        self.client.force_login(self.admin_user)
        self.assertEqual(self.client.get(reverse('tickets:user_edit', args=[self.superuser.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('tickets:user_toggle_active', args=[self.superuser.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('tickets:user_delete', args=[self.superuser.pk])).status_code, 403)

    def test_management_list_renders_required_columns_and_edit_link(self):
        self.client.force_login(self.admin_user)
        resp = self.client.get(reverse('tickets:management') + '?tab=users')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Ngày tạo')
        self.assertContains(resp, reverse('tickets:user_add'))
        self.assertContains(resp, reverse('tickets:user_edit', args=[self.target_user.pk]))
        self.assertNotContains(resp, f'/admin/auth/user/{self.target_user.pk}/change/')

    def test_admin_can_add_edit_assign_permissions_lock_unlock_reset_password_and_delete(self):
        self.client.force_login(self.admin_user)

        # 1. Add user
        add_resp = self.client.post(reverse('tickets:user_add'), {
            'username': 'created_member',
            'first_name': 'Created',
            'last_name': 'User',
            'email': 'created@ut.edu.vn',
            'phone': '0909123456',
            'department': 'Phòng IT',
            'role': self.tech_role.pk,
            'is_active': 'on',
            'email_verified': 'on',
            'groups': [self.group.pk],
            'user_permissions': [self.permission.pk] if self.permission else [],
            'password1': 'StrongPass!999',
            'password2': 'StrongPass!999',
        })
        self.assertEqual(add_resp.status_code, 302)
        created = User.objects.get(username='created_member')
        self.assertEqual(created.email, 'created@ut.edu.vn')
        self.assertEqual(created.profile.role, self.tech_role)
        self.assertEqual(created.profile.department, 'Phòng IT')
        self.assertTrue(created.groups.filter(pk=self.group.pk).exists())
        self.assertNotEqual(created.password, 'StrongPass!999')
        self.assertTrue(created.check_password('StrongPass!999'))

        # 2. Edit info + role
        edit_resp = self.client.post(reverse('tickets:user_edit', args=[created.pk]), {
            'username': 'created_member',
            'first_name': 'Updated',
            'last_name': 'Technician',
            'email': 'updated@ut.edu.vn',
            'phone': '0909000111',
            'department': 'Phòng Mạng',
            'role': self.user_role.pk,
            'is_active': 'on',
            'email_verified': 'on',
        })
        self.assertEqual(edit_resp.status_code, 302)
        created.refresh_from_db()
        self.assertEqual(created.first_name, 'Updated')
        self.assertEqual(created.email, 'updated@ut.edu.vn')
        self.assertEqual(created.profile.role, self.user_role)
        self.assertEqual(created.profile.department, 'Phòng Mạng')

        # 3. Lock & Unlock
        lock_resp = self.client.post(reverse('tickets:user_toggle_active', args=[created.pk]))
        self.assertEqual(lock_resp.status_code, 302)
        created.refresh_from_db()
        self.assertFalse(created.is_active)

        unlock_resp = self.client.post(reverse('tickets:user_toggle_active', args=[created.pk]))
        self.assertEqual(unlock_resp.status_code, 302)
        created.refresh_from_db()
        self.assertTrue(created.is_active)

        # 4. Reset password
        pw_resp = self.client.post(reverse('tickets:user_reset_password', args=[created.pk]), {
            'new_password1': 'NewStrongPass!888',
            'new_password2': 'NewStrongPass!888',
        })
        self.assertEqual(pw_resp.status_code, 302)
        created.refresh_from_db()
        self.assertTrue(created.check_password('NewStrongPass!888'))
        self.assertFalse(created.check_password('StrongPass!999'))

        # 5. Delete user
        del_resp = self.client.post(reverse('tickets:user_delete', args=[created.pk]))
        self.assertEqual(del_resp.status_code, 302)
        self.assertFalse(User.objects.filter(pk=created.pk).exists())

    def test_admin_cannot_self_lock_self_delete_or_self_demote(self):
        self.client.force_login(self.admin_user)

        # Self-lock blocked
        self.assertEqual(
            self.client.post(reverse('tickets:user_toggle_active', args=[self.admin_user.pk])).status_code,
            403,
        )
        self.admin_user.refresh_from_db()
        self.assertTrue(self.admin_user.is_active)

        # Self-delete blocked
        self.assertEqual(
            self.client.post(reverse('tickets:user_delete', args=[self.admin_user.pk])).status_code,
            403,
        )
        self.assertTrue(User.objects.filter(pk=self.admin_user.pk).exists())

        # Self-demote blocked in edit form
        demote_resp = self.client.post(reverse('tickets:user_edit', args=[self.admin_user.pk]), {
            'username': self.admin_user.username,
            'first_name': self.admin_user.first_name,
            'last_name': self.admin_user.last_name,
            'email': self.admin_user.email,
            'role': self.user_role.pk,
            'is_active': 'on',
            'is_staff': 'on',
        })
        self.assertEqual(demote_resp.status_code, 200)
        self.admin_user.refresh_from_db()
        self.assertEqual(self.admin_user.profile.role, self.admin_role)
