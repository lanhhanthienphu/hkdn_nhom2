import time
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.views import (
    LoginView,
    PasswordResetCompleteView,
    PasswordResetConfirmView,
    PasswordResetDoneView,
    PasswordResetView,
)
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.encoding import force_str
from django.utils.http import url_has_allowed_host_and_scheme, urlsafe_base64_decode
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from .emails import send_verification_email_after_commit
from .forms import (
    HelpdeskPasswordResetForm,
    HelpdeskSetPasswordForm,
    LoginForm,
    RegisterForm,
    ResendVerificationEmailForm,
)
from .models import UserProfile
from .tokens import email_verification_token

User = get_user_model()
PENDING_EMAIL_SESSION_KEY = 'pending_verification_email'
RESEND_LAST_SENT_SESSION_KEY = 'verify_email_last_sent_ts'


def _safe_next_url(request):
    next_url = (request.POST.get('next') or request.GET.get('next') or '').strip()
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return ''


def _url_with_next(route_name, next_url=''):
    url = reverse(route_name)
    if next_url:
        return f"{url}?{urlencode({'next': next_url})}"
    return url


@method_decorator(never_cache, name='dispatch')
class HelpdeskLoginView(LoginView):
    template_name = 'accounts/login.html'
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        form = context.get('form')
        has_unverified_error = False
        if form is not None and form.errors:
            for err in form.non_field_errors().as_data():
                if getattr(err, 'code', None) == 'unverified_email':
                    has_unverified_error = True
                    break
        context['has_unverified_error'] = has_unverified_error
        return context


@never_cache
@require_http_methods(['GET', 'POST'])
def register_view(request):
    next_url = _safe_next_url(request)
    if request.user.is_authenticated:
        return redirect(next_url or 'tickets:home')
    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                user = form.save()
                send_verification_email_after_commit(user, next_url=next_url)
            request.session[PENDING_EMAIL_SESSION_KEY] = user.email
            return redirect(_url_with_next('accounts:verify_email_sent', next_url))
    else:
        form = RegisterForm()
    return render(request, 'accounts/register.html', {'form': form, 'next': next_url})


@never_cache
@require_GET
def verify_email_sent_view(request):
    next_url = _safe_next_url(request)
    pending_email = request.session.get(PENDING_EMAIL_SESSION_KEY, '')
    return render(request, 'accounts/verify_email_sent.html', {
        'pending_email': pending_email,
        'next': next_url,
    })


@never_cache
@require_http_methods(['GET', 'POST'])
def verify_email_resend_view(request):
    next_url = _safe_next_url(request)
    initial_email = request.session.get(PENDING_EMAIL_SESSION_KEY, '')
    if request.method == 'POST':
        form = ResendVerificationEmailForm(request.POST)
        if form.is_valid():
            cooldown = getattr(settings, 'EMAIL_VERIFICATION_RESEND_COOLDOWN', 60)
            now_ts = time.time()
            last_sent = request.session.get(RESEND_LAST_SENT_SESSION_KEY)
            if cooldown > 0 and last_sent and (now_ts - last_sent) < cooldown:
                remaining = max(1, int(cooldown - (now_ts - last_sent)))
                form.add_error(
                    None,
                    _('Bạn vừa yêu cầu gửi email xác thực. Vui lòng đợi khoảng %(seconds)s giây rồi thử lại.') % {'seconds': remaining},
                )
            else:
                email = form.cleaned_data['email']
                users = User.objects.select_related('profile').filter(email__iexact=email, is_active=True)
                for user in users:
                    profile = getattr(user, 'profile', None)
                    if profile is not None and not profile.email_verified:
                        send_verification_email_after_commit(user, next_url=next_url)
                request.session[RESEND_LAST_SENT_SESSION_KEY] = now_ts
                request.session[PENDING_EMAIL_SESSION_KEY] = email
                messages.success(
                    request,
                    _('Nếu địa chỉ email này đã đăng ký và chưa được xác thực, hệ thống đã gửi lại liên kết xác thực.'),
                )
                return redirect(_url_with_next('accounts:verify_email_sent', next_url))
    else:
        form = ResendVerificationEmailForm(initial={'email': initial_email} if initial_email else None)
    return render(request, 'accounts/verify_email_resend.html', {
        'form': form,
        'next': next_url,
    })


@never_cache
@require_GET
def verify_email_confirm_view(request, uidb64, token):
    next_url = _safe_next_url(request)
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.select_related('profile').get(pk=uid)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None

    if user is not None and user.is_active and email_verification_token.check_token(user, token):
        with transaction.atomic():
            profile, _ = UserProfile.objects.select_for_update().get_or_create(user=user)
            if not profile.email_verified:
                profile.email_verified = True
                profile.email_verified_at = timezone.now()
                profile.save(update_fields=['email_verified', 'email_verified_at'])
        request.session.pop(PENDING_EMAIL_SESSION_KEY, None)
        response = render(request, 'accounts/verify_email_complete.html', {
            'verified_user': user,
            'next': next_url,
        })
        response['Referrer-Policy'] = 'no-referrer'
        return response

    response = render(request, 'accounts/verify_email_invalid.html', {
        'next': next_url,
    }, status=400)
    response['Referrer-Policy'] = 'no-referrer'
    return response


@method_decorator(never_cache, name='dispatch')
class HelpdeskPasswordResetView(PasswordResetView):
    template_name = 'accounts/password_reset_form.html'
    form_class = HelpdeskPasswordResetForm
    email_template_name = 'accounts/emails/password_reset_email.txt'
    html_email_template_name = 'accounts/emails/password_reset_email.html'
    subject_template_name = 'accounts/emails/password_reset_subject.txt'
    success_url = reverse_lazy('accounts:password_reset_done')


@method_decorator(never_cache, name='dispatch')
class HelpdeskPasswordResetDoneView(PasswordResetDoneView):
    template_name = 'accounts/password_reset_done.html'


@method_decorator(never_cache, name='dispatch')
class HelpdeskPasswordResetConfirmView(PasswordResetConfirmView):
    template_name = 'accounts/password_reset_confirm.html'
    form_class = HelpdeskSetPasswordForm
    success_url = reverse_lazy('accounts:password_reset_complete')

    def form_valid(self, form):
        response = super().form_valid(form)
        UserProfile.objects.filter(
            user=form.user,
            email_verified=False,
        ).update(email_verified=True, email_verified_at=timezone.now())
        return response


@method_decorator(never_cache, name='dispatch')
class HelpdeskPasswordResetCompleteView(PasswordResetCompleteView):
    template_name = 'accounts/password_reset_complete.html'
