from django.utils.translation import gettext_lazy as _


def user_roles(request):
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return {
            'is_admin': False,
            'is_technician': False,
            'role_name': '',
            'role_badge_class': '',
        }

    is_admin = False
    is_tech = False
    role_name = _('Người dùng')
    role_badge_class = 'badge-role-user'

    if user.is_superuser:
        is_admin = True
        is_tech = True
        role_name = _('Quản trị viên')
        role_badge_class = 'badge-role-admin'
    elif hasattr(user, 'profile'):
        if user.profile.is_admin():
            is_admin = True
            is_tech = True
            role_name = _('Quản trị viên')
            role_badge_class = 'badge-role-admin'
        elif user.profile.is_technician():
            is_tech = True
            role_name = _('Kỹ thuật viên')
            role_badge_class = 'badge-role-tech'
        else:
            role_name = _('Người dùng')
            role_badge_class = 'badge-role-user'

    return {
        'is_admin': is_admin,
        'is_technician': is_tech,
        'role_name': role_name,
        'role_badge_class': role_badge_class,
    }

