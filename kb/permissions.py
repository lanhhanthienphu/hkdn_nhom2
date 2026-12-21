"""Knowledge-base administration follows the Helpdesk administrator role."""


def can_manage_articles(user):
    if not user.is_authenticated or not user.is_active:
        return False
    profile = getattr(user, "profile", None)
    return user.is_superuser or (profile is not None and profile.is_admin())
