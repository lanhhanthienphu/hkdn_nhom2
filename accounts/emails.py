"""Email builders and after-commit senders for account verification and password reset."""

from functools import partial
import logging
from urllib.parse import urlencode, urlsplit

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import EmailMultiAlternatives
from django.core.validators import URLValidator, validate_email
from django.db import transaction
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from .tokens import email_verification_token

logger = logging.getLogger(__name__)


def get_trusted_origin():
    """Return validated scheme://host[:port] from HELPDESK_BASE_URL."""
    origin = getattr(settings, "HELPDESK_BASE_URL", "http://127.0.0.1:8000")
    if not isinstance(origin, str):
        raise ValidationError("HELPDESK_BASE_URL phải là URL HTTP/HTTPS hợp lệ.")
    origin = origin.strip().rstrip("/")
    URLValidator(schemes=["http", "https"])(origin)
    parts = urlsplit(origin)
    if parts.username is not None or parts.password is not None or parts.path or "?" in origin or "#" in origin:
        raise ValidationError("HELPDESK_BASE_URL chỉ gồm giao thức, tên miền và cổng nếu có.")
    return origin


def get_trusted_protocol_and_domain():
    """Return (protocol, netloc) tuple extracted from HELPDESK_BASE_URL."""
    parts = urlsplit(get_trusted_origin())
    return parts.scheme, parts.netloc


def build_verification_url(user, next_url=""):
    uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
    token = email_verification_token.make_token(user)
    path = reverse("accounts:verify_email_confirm", kwargs={"uidb64": uidb64, "token": token})
    if next_url:
        path = f"{path}?{urlencode({'next': next_url})}"
    return get_trusted_origin() + path


def build_verification_email(user, next_url=""):
    to_email = (user.email or "").strip()
    validate_email(to_email)
    verify_url = build_verification_url(user, next_url=next_url)
    recipient_name = user.get_full_name() or user.get_username()
    context = {
        "heading": "Xác thực địa chỉ email",
        "recipient_name": recipient_name,
        "username": user.get_username(),
        "verify_url": verify_url,
    }
    message = EmailMultiAlternatives(
        subject="[Helpdesk] Xác thực địa chỉ email tài khoản",
        body=render_to_string("accounts/emails/verify_email.txt", context),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[to_email],
    )
    message.attach_alternative(
        render_to_string("accounts/emails/verify_email.html", context),
        "text/html",
    )
    return message


def send_verification_email_after_commit(user, *, next_url="", database=None, mailer="default"):
    """Validate and schedule verification email delivery after DB commit."""
    if not user.pk or not user.is_active or not (user.email or "").strip():
        return False
    try:
        message = build_verification_email(user, next_url=next_url)
    except ValidationError as error:
        logger.warning(
            "Skipped verification email for user %s: %s",
            user.pk,
            "; ".join(error.messages),
        )
        return False
    db_alias = database or user._state.db or "default"
    transaction.on_commit(
        partial(message.send, using=mailer),
        using=db_alias,
        robust=True,
    )
    return True
