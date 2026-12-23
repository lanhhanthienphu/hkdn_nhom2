from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from accounts.admin_forms import AdminSetPasswordForm, AdminUserChangeForm, AdminUserCreateForm
from accounts.models import UserProfile

from .views import is_admin_user

User = get_user_model()


def _require_helpdesk_admin(request):
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated or not user.is_active or not is_admin_user(user):
        return HttpResponseForbidden(_('Bạn không có quyền quản lý tài khoản.'))
    return None


def _can_manage_target_user(actor, target_user):
    if target_user.is_superuser and not actor.is_superuser:
        return False
    return True


def _management_users_url():
    return f"{reverse('tickets:management')}?tab=users"


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
def user_add_view(request):
    denied = _require_helpdesk_admin(request)
    if denied:
        return denied

    form = AdminUserCreateForm(request.POST or None, actor=request.user)
    if request.method == 'POST' and form.is_valid():
        created_user = form.save()
        messages.success(
            request,
            _('Đã tạo tài khoản %(username)s thành công.') % {'username': created_user.username},
        )
        return redirect('tickets:user_edit', user_id=created_user.pk)

    return render(request, 'tickets/user_add.html', {
        'form': form,
        'management_url': _management_users_url(),
    })


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
def user_edit_view(request, user_id):
    denied = _require_helpdesk_admin(request)
    if denied:
        return denied

    target_user = get_object_or_404(
        User.objects.select_related('profile', 'profile__role').prefetch_related('groups', 'user_permissions'),
        pk=user_id,
    )
    if not _can_manage_target_user(request.user, target_user):
        return HttpResponseForbidden(_('Bạn không có quyền chỉnh sửa tài khoản Superuser.'))

    UserProfile.objects.get_or_create(user=target_user)

    if request.method == 'POST':
        form = AdminUserChangeForm(request.POST, instance=target_user, actor=request.user)
        if form.is_valid():
            form.save()
            messages.success(
                request,
                _('Đã cập nhật thông tin tài khoản %(username)s.') % {'username': target_user.username},
            )
            return redirect('tickets:user_edit', user_id=target_user.pk)
    else:
        form = AdminUserChangeForm(instance=target_user, actor=request.user)

    password_form = AdminSetPasswordForm(target_user=target_user)
    is_self = target_user.pk == request.user.pk

    return render(request, 'tickets/user_edit.html', {
        'target_user': target_user,
        'form': form,
        'password_form': password_form,
        'is_self': is_self,
        'management_url': _management_users_url(),
        'created_ticket_count': target_user.created_tickets.count(),
        'assigned_ticket_count': target_user.assigned_tickets.count(),
    })


@login_required
@require_POST
def user_toggle_active_view(request, user_id):
    denied = _require_helpdesk_admin(request)
    if denied:
        return denied

    target_user = get_object_or_404(User, pk=user_id)
    if not _can_manage_target_user(request.user, target_user):
        return HttpResponseForbidden(_('Bạn không có quyền thay đổi trạng thái tài khoản Superuser.'))

    if target_user.pk == request.user.pk:
        return HttpResponseForbidden(_('Bạn không thể tự khóa hoặc vô hiệu hóa tài khoản đang đăng nhập.'))

    target_user.is_active = not target_user.is_active
    target_user.save(update_fields=['is_active'])

    if target_user.is_active:
        messages.success(request, _('Đã mở khóa tài khoản %(username)s.') % {'username': target_user.username})
    else:
        messages.warning(request, _('Đã khóa tài khoản %(username)s.') % {'username': target_user.username})
    return redirect('tickets:user_edit', user_id=target_user.pk)


@login_required
@require_POST
def user_reset_password_view(request, user_id):
    denied = _require_helpdesk_admin(request)
    if denied:
        return denied

    target_user = get_object_or_404(
        User.objects.select_related('profile', 'profile__role'),
        pk=user_id,
    )
    if not _can_manage_target_user(request.user, target_user):
        return HttpResponseForbidden(_('Bạn không có quyền đặt lại mật khẩu tài khoản Superuser.'))

    password_form = AdminSetPasswordForm(request.POST, target_user=target_user)
    if password_form.is_valid():
        password_form.save()
        if target_user.pk == request.user.pk:
            update_session_auth_hash(request, target_user)
        messages.success(
            request,
            _('Đã đặt lại mật khẩu cho tài khoản %(username)s.') % {'username': target_user.username},
        )
        return redirect('tickets:user_edit', user_id=target_user.pk)

    UserProfile.objects.get_or_create(user=target_user)
    form = AdminUserChangeForm(instance=target_user, actor=request.user)
    return render(request, 'tickets/user_edit.html', {
        'target_user': target_user,
        'form': form,
        'password_form': password_form,
        'is_self': target_user.pk == request.user.pk,
        'management_url': _management_users_url(),
        'created_ticket_count': target_user.created_tickets.count(),
        'assigned_ticket_count': target_user.assigned_tickets.count(),
    }, status=400)


@login_required
@require_POST
def user_delete_view(request, user_id):
    denied = _require_helpdesk_admin(request)
    if denied:
        return denied

    target_user = get_object_or_404(User, pk=user_id)
    if not _can_manage_target_user(request.user, target_user):
        return HttpResponseForbidden(_('Bạn không có quyền xóa tài khoản Superuser.'))

    if target_user.pk == request.user.pk:
        return HttpResponseForbidden(_('Bạn không thể tự xóa tài khoản đang đăng nhập.'))

    username = target_user.username
    target_user.delete()
    messages.success(request, _('Đã xóa tài khoản %(username)s.') % {'username': username})
    return redirect(_management_users_url())
