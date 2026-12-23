# accounts/forms.py
from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordResetForm,
    SetPasswordForm,
    UserCreationForm,
)
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.utils.translation import gettext, gettext_lazy as _

from .emails import get_trusted_protocol_and_domain
from .models import UserProfile

User = get_user_model()


def get_allowed_registration_email_domains():
    raw_domains = getattr(settings, 'ALLOWED_REGISTRATION_EMAIL_DOMAINS', ('ut.edu.vn',))
    normalized = []
    for item in raw_domains:
        domain = str(item or '').strip().lstrip('@').lower()
        if domain and domain not in normalized:
            normalized.append(domain)
    return normalized or ['ut.edu.vn']


def is_allowed_registration_email(email):
    local, sep, domain = (email or '').strip().lower().rpartition('@')
    if not sep or not local or not domain:
        return False
    return domain in get_allowed_registration_email_domains()


def style_fields(form):
    for name, field in form.fields.items():
        field.widget.attrs.update({'class': 'form-control'})
        if 'password' in name:
            field.widget.attrs['autocomplete'] = 'new-password'


class LoginForm(AuthenticationForm):
    error_messages = {
        'invalid_login': _('Tên đăng nhập hoặc mật khẩu không đúng. Vui lòng kiểm tra lại.'),
        'inactive': _('Tài khoản này chưa được kích hoạt hoặc đã bị vô hiệu hóa.'),
        'unverified_email': _(
            'Email của bạn chưa được xác thực. Vui lòng kiểm tra hộp thư và nhấn vào liên kết xác thực '
            'trước khi đăng nhập.'
        ),
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_fields(self)
        self.fields['username'].label = _('Tên đăng nhập')
        self.fields['username'].widget.attrs['autocomplete'] = 'username'
        self.fields['password'].label = _('Mật khẩu')
        self.fields['password'].widget.attrs['autocomplete'] = 'current-password'

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if user.is_superuser:
            return
        try:
            profile = user.profile
        except UserProfile.DoesNotExist:
            return
        if not profile.email_verified:
            raise forms.ValidationError(
                self.error_messages['unverified_email'],
                code='unverified_email',
            )


class RegisterForm(UserCreationForm):
    username = forms.CharField(
        label=_("Tên đăng nhập"),
        max_length=150,
        validators=[UnicodeUsernameValidator()],
        widget=forms.TextInput(attrs={'autocomplete': 'username'}),
        help_text=_("Tối đa 150 ký tự. Chỉ bao gồm chữ cái, số và các ký tự @/./+/-/_."),
    )
    email = forms.EmailField(
        label=_("Địa chỉ email"),
        required=True,
        help_text=_("Chỉ chấp nhận email có đuôi @ut.edu.vn."),
    )

    class Meta:
        model = User
        fields = ['username', 'email']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_fields(self)
        allowed_domains = get_allowed_registration_email_domains()
        formatted_domains = ', '.join(f'@{domain}' for domain in allowed_domains)
        self.fields['email'].widget.attrs.update({
            'autocomplete': 'email',
            'placeholder': f'tenban@{allowed_domains[0]}',
        })
        self.fields['email'].help_text = gettext('Chỉ chấp nhận email có đuôi %(domains)s.') % {'domains': formatted_domains}

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip().lower()
        if not is_allowed_registration_email(email):
            allowed_domains = ', '.join(f'@{domain}' for domain in get_allowed_registration_email_domains())
            raise forms.ValidationError(
                gettext('Chỉ chấp nhận địa chỉ email có đuôi %(domains)s.') % {'domains': allowed_domains},
                code='disallowed_email_domain',
            )
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(_('Địa chỉ email này đã được đăng ký cho một tài khoản khác.'))
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data['email']
        if commit:
            user.save()
            profile, _ = UserProfile.objects.get_or_create(user=user)
            profile.email_verified = False
            profile.email_verified_at = None
            profile.save(update_fields=['email_verified', 'email_verified_at'])
            user.profile = profile
        return user


class ResendVerificationEmailForm(forms.Form):
    email = forms.EmailField(
        label=_('Địa chỉ email đã đăng ký'),
        required=True,
        widget=forms.EmailInput(attrs={'autocomplete': 'email', 'placeholder': 'tenban@ut.edu.vn'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_fields(self)
        self.fields['email'].error_messages.update({
            'required': _('Vui lòng nhập địa chỉ email.'),
            'invalid': _('Địa chỉ email không hợp lệ.'),
        })

    def clean_email(self):
        return (self.cleaned_data.get('email') or '').strip().lower()


class HelpdeskPasswordResetForm(PasswordResetForm):
    email = forms.EmailField(
        label=_('Địa chỉ email'),
        max_length=254,
        widget=forms.EmailInput(attrs={'autocomplete': 'email', 'placeholder': 'tenban@ut.edu.vn'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_fields(self)
        self.fields['email'].error_messages.update({
            'required': _('Vui lòng nhập địa chỉ email.'),
            'invalid': _('Địa chỉ email không hợp lệ.'),
        })

    def save(
        self,
        domain_override=None,
        subject_template_name='accounts/emails/password_reset_subject.txt',
        email_template_name='accounts/emails/password_reset_email.txt',
        use_https=False,
        token_generator=None,
        from_email=None,
        request=None,
        html_email_template_name='accounts/emails/password_reset_email.html',
        extra_email_context=None,
    ):
        protocol, trusted_domain = get_trusted_protocol_and_domain()
        kwargs = {
            'domain_override': domain_override or trusted_domain,
            'subject_template_name': subject_template_name,
            'email_template_name': email_template_name,
            'use_https': use_https or (protocol == 'https'),
            'from_email': from_email,
            'request': request,
            'html_email_template_name': html_email_template_name,
            'extra_email_context': extra_email_context,
        }
        if token_generator is not None:
            kwargs['token_generator'] = token_generator
        return super().save(**kwargs)


class HelpdeskSetPasswordForm(SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_fields(self)
        self.fields['new_password1'].label = _('Mật khẩu mới')
        self.fields['new_password2'].label = _('Xác nhận mật khẩu mới')
        for field in self.fields.values():
            field.error_messages.update({
                'required': _('Vui lòng nhập thông tin này.'),
            })
