from django.contrib.auth.tokens import PasswordResetTokenGenerator

from .models import UserProfile


class EmailVerificationTokenGenerator(PasswordResetTokenGenerator):
    """Single-use time-limited token bound to the user's email and verification state."""

    key_salt = "accounts.tokens.EmailVerificationTokenGenerator"

    def _make_hash_value(self, user, timestamp):
        verified = bool(
            UserProfile.objects.filter(user_id=user.pk)
            .values_list("email_verified", flat=True)
            .first()
        )
        email = (user.email or "").strip().lower()
        return f"{user.pk}{email}{user.is_active}{verified}{timestamp}"


email_verification_token = EmailVerificationTokenGenerator()
