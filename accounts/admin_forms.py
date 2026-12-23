from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .models import Role, UserProfile

User = get_user_model()

ADMIN_ROLE_NAMES = ('admin', 'quản trị viên', 'quantri')


def _is_admin_role_obj(role):
    return bool(role and role.name.strip().lower() in ADMIN_ROLE_NAMES)


def _permission_queryset():
    return (
        Permission.objects.select_related('content_type')
        .order_by('content_type__app_label', 'content_type__model', 'codename')
    )


class AdminUserCreateForm(forms.Form):
    username = forms.CharField(
        label=_('Tên đăng nhập'),
        max_length=150,
        validators=[UnicodeUsernameValidator()],
        widget=forms.TextInput(attrs={'class': 'form-control', 'autocomplete': 'off'}),
    )
    first_name = forms.CharField(
        label=_('Họ'),
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    last_name = forms.CharField(
        label=_('Tên'),
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    email = forms.EmailField(
        label=_('Email'),
        required=False,
        widget=forms.EmailInput(attrs={'class': 'form-control', 'autocomplete': 'off'}),
    )
    phone = forms.CharField(
        label=_('Số điện thoại'),
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    department = forms.CharField(
        label=_('Phòng ban'),
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    role = forms.ModelChoiceField(
        label=_('Vai trò Helpdesk'),
        queryset=Role.objects.order_by('id'),
        required=False,
        empty_label=_('Chưa gán vai trò'),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    is_active = forms.BooleanField(
        label=_('Tài khoản đang hoạt động'),
        required=False,
        initial=True,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )
    is_staff = forms.BooleanField(
        label=_('Quyền truy cập Django Admin (staff)'),
        required=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )
    is_superuser = forms.BooleanField(
        label=_('Quản trị tối cao (superuser)'),
        required=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )
    email_verified = forms.BooleanField(
        label=_('Đã xác thực email'),
        required=False,
        initial=True,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )
    groups = forms.ModelMultipleChoiceField(
        label=_('Nhóm quyền (Groups)'),
        queryset=Group.objects.order_by('name'),
        required=False,
        widget=forms.CheckboxSelectMultiple(),
    )
    user_permissions = forms.ModelMultipleChoiceField(
        label=_('Quyền truy cập chi tiết'),
        queryset=_permission_queryset(),
        required=False,
        widget=forms.SelectMultiple(attrs={'class': 'form-select', 'size': '8'}),
    )
    password1 = forms.CharField(
        label=_('Mật khẩu'),
        strip=False,
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'autocomplete': 'new-password'}),
    )
    password2 = forms.CharField(
        label=_('Xác nhận mật khẩu'),
        strip=False,
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'autocomplete': 'new-password'}),
    )

    def __init__(self, *args, actor=None, **kwargs):
        self.actor = actor
        super().__init__(*args, **kwargs)
        if not (actor and actor.is_superuser):
            self.fields['is_superuser'].disabled = True
            self.fields['is_superuser'].help_text = _('Chỉ Superuser mới có thể cấp quyền Superuser.')

    def clean_username(self):
        username = (self.cleaned_data.get('username') or '').strip()
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError(_('Tên đăng nhập này đã tồn tại.'))
        return username

    def clean_email(self):
        return (self.cleaned_data.get('email') or '').strip()

    def clean_is_superuser(self):
        value = bool(self.cleaned_data.get('is_superuser'))
        if value and not (self.actor and self.actor.is_superuser):
            raise ValidationError(_('Chỉ Superuser mới có thể cấp quyền Superuser.'))
        return value

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get('password1')
        p2 = cleaned.get('password2')
        if p1 and p2 and p1 != p2:
            self.add_error('password2', _('Mật khẩu xác nhận không khớp.'))
        elif p1:
            temp_user = User(
                username=cleaned.get('username', ''),
                first_name=cleaned.get('first_name', ''),
                last_name=cleaned.get('last_name', ''),
                email=cleaned.get('email', ''),
            )
            try:
                validate_password(p1, user=temp_user)
            except ValidationError as exc:
                self.add_error('password1', exc)
        return cleaned

    def save(self):
        cleaned = self.cleaned_data
        user = User.objects.create_user(
            username=cleaned['username'],
            email=cleaned['email'],
            password=cleaned['password1'],
            first_name=cleaned.get('first_name', '').strip(),
            last_name=cleaned.get('last_name', '').strip(),
        )
        user.is_active = bool(cleaned.get('is_active'))
        user.is_staff = bool(cleaned.get('is_staff'))
        user.is_superuser = bool(cleaned.get('is_superuser')) if (self.actor and self.actor.is_superuser) else False
        user.save(update_fields=['is_active', 'is_staff', 'is_superuser'])

        user.groups.set(cleaned.get('groups') or [])
        user.user_permissions.set(cleaned.get('user_permissions') or [])

        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.role = cleaned.get('role')
        profile.phone = (cleaned.get('phone') or '').strip()
        profile.department = (cleaned.get('department') or '').strip()
        verified = bool(cleaned.get('email_verified'))
        profile.email_verified = verified
        profile.email_verified_at = timezone.now() if verified else None
        profile.save()
        return user


class AdminUserChangeForm(forms.Form):
    username = forms.CharField(
        label=_('Tên đăng nhập'),
        max_length=150,
        validators=[UnicodeUsernameValidator()],
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    first_name = forms.CharField(
        label=_('Họ'),
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    last_name = forms.CharField(
        label=_('Tên'),
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    email = forms.EmailField(
        label=_('Email'),
        required=False,
        widget=forms.EmailInput(attrs={'class': 'form-control'}),
    )
    phone = forms.CharField(
        label=_('Số điện thoại'),
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    department = forms.CharField(
        label=_('Phòng ban'),
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    role = forms.ModelChoiceField(
        label=_('Vai trò Helpdesk'),
        queryset=Role.objects.order_by('id'),
        required=False,
        empty_label=_('Chưa gán vai trò'),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    is_active = forms.BooleanField(
        label=_('Tài khoản đang hoạt động'),
        required=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )
    is_staff = forms.BooleanField(
        label=_('Quyền truy cập Django Admin (staff)'),
        required=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )
    is_superuser = forms.BooleanField(
        label=_('Quản trị tối cao (superuser)'),
        required=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )
    email_verified = forms.BooleanField(
        label=_('Đã xác thực email'),
        required=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )
    groups = forms.ModelMultipleChoiceField(
        label=_('Nhóm quyền (Groups)'),
        queryset=Group.objects.order_by('name'),
        required=False,
        widget=forms.CheckboxSelectMultiple(),
    )
    user_permissions = forms.ModelMultipleChoiceField(
        label=_('Quyền truy cập chi tiết'),
        queryset=_permission_queryset(),
        required=False,
        widget=forms.SelectMultiple(attrs={'class': 'form-select', 'size': '8'}),
    )

    def __init__(self, *args, instance, actor=None, **kwargs):
        self.instance = instance
        self.actor = actor
        profile = getattr(instance, 'profile', None)
        initial = kwargs.setdefault('initial', {})
        initial.setdefault('username', instance.username)
        initial.setdefault('first_name', instance.first_name)
        initial.setdefault('last_name', instance.last_name)
        initial.setdefault('email', instance.email)
        initial.setdefault('is_active', instance.is_active)
        initial.setdefault('is_staff', instance.is_staff)
        initial.setdefault('is_superuser', instance.is_superuser)
        initial.setdefault('groups', instance.groups.all())
        initial.setdefault('user_permissions', instance.user_permissions.all())
        if profile is not None:
            initial.setdefault('phone', profile.phone)
            initial.setdefault('department', profile.department)
            initial.setdefault('role', profile.role_id)
            initial.setdefault('email_verified', profile.email_verified)
        super().__init__(*args, **kwargs)

        if not (actor and actor.is_superuser):
            self.fields['is_superuser'].disabled = True
            self.fields['is_superuser'].help_text = _('Chỉ Superuser mới có thể thay đổi quyền Superuser.')
        if actor and actor.pk == instance.pk:
            self.fields['is_active'].disabled = True
            self.fields['is_active'].help_text = _('Bạn không thể tự khóa tài khoản đang đăng nhập.')

    def clean_username(self):
        username = (self.cleaned_data.get('username') or '').strip()
        if User.objects.filter(username__iexact=username).exclude(pk=self.instance.pk).exists():
            raise ValidationError(_('Tên đăng nhập này đã được sử dụng bởi tài khoản khác.'))
        return username

    def clean_email(self):
        return (self.cleaned_data.get('email') or '').strip()

    def clean_is_superuser(self):
        if not (self.actor and self.actor.is_superuser):
            return self.instance.is_superuser
        value = bool(self.cleaned_data.get('is_superuser'))
        if self.actor and self.actor.pk == self.instance.pk and self.instance.is_superuser and not value:
            raise ValidationError(_('Bạn không thể tự hạ quyền Superuser của chính mình.'))
        return value

    def clean_is_active(self):
        value = bool(self.cleaned_data.get('is_active'))
        if self.actor and self.actor.pk == self.instance.pk and not value:
            raise ValidationError(_('Bạn không thể tự khóa tài khoản đang đăng nhập.'))
        return value

    def clean(self):
        cleaned = super().clean()
        if self.actor and self.actor.pk == self.instance.pk:
            new_role = cleaned.get('role')
            if not self.instance.is_superuser and not _is_admin_role_obj(new_role):
                self.add_error('role', _('Bạn không thể tự hạ vai trò quản trị của chính mình.'))
            if self.instance.is_staff and not cleaned.get('is_staff'):
                self.add_error('is_staff', _('Bạn không thể tự gỡ quyền staff của chính mình.'))
        return cleaned

    def save(self):
        cleaned = self.cleaned_data
        user = self.instance
        user.username = cleaned['username']
        user.first_name = (cleaned.get('first_name') or '').strip()
        user.last_name = (cleaned.get('last_name') or '').strip()
        user.email = cleaned['email']
        if not (self.actor and self.actor.pk == user.pk):
            user.is_active = bool(cleaned.get('is_active'))
        user.is_staff = bool(cleaned.get('is_staff'))
        if self.actor and self.actor.is_superuser:
            user.is_superuser = bool(cleaned.get('is_superuser'))
        user.save()

        user.groups.set(cleaned.get('groups') or [])
        user.user_permissions.set(cleaned.get('user_permissions') or [])

        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.role = cleaned.get('role')
        profile.phone = (cleaned.get('phone') or '').strip()
        profile.department = (cleaned.get('department') or '').strip()
        verified = bool(cleaned.get('email_verified'))
        if verified and not profile.email_verified_at:
            profile.email_verified_at = timezone.now()
        elif not verified:
            profile.email_verified_at = None
        profile.email_verified = verified
        profile.save()
        return user


class AdminSetPasswordForm(forms.Form):
    new_password1 = forms.CharField(
        label=_('Mật khẩu mới'),
        strip=False,
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'autocomplete': 'new-password'}),
    )
    new_password2 = forms.CharField(
        label=_('Xác nhận mật khẩu mới'),
        strip=False,
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'autocomplete': 'new-password'}),
    )

    def __init__(self, *args, target_user, **kwargs):
        self.target_user = target_user
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get('new_password1')
        p2 = cleaned.get('new_password2')
        if p1 and p2 and p1 != p2:
            self.add_error('new_password2', _('Mật khẩu xác nhận không khớp.'))
        elif p1:
            try:
                validate_password(p1, user=self.target_user)
            except ValidationError as exc:
                self.add_error('new_password1', exc)
        return cleaned

    def save(self):
        self.target_user.set_password(self.cleaned_data['new_password1'])
        self.target_user.save(update_fields=['password'])
        return self.target_user
