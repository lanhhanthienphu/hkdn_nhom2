import json

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from .models import Ticket, TicketChatMessage, TicketChatReadState

MAX_CHAT_MESSAGE_LENGTH = 2000


def _user_display_name(user):
    if not user:
        return ''
    return (user.get_full_name() or user.get_username()).strip()


def _user_initials(user):
    name = _user_display_name(user)
    if not name:
        return '?'
    parts = [p for p in name.split() if p]
    if len(parts) >= 2:
        return (parts[0][0] + parts[-1][0]).upper()
    return name[:2].upper()


def _sender_role_info(ticket, user):
    if ticket.assigned_to_id and user.id == ticket.assigned_to_id:
        return 'tech', _('Kỹ thuật viên phụ trách')
    if ticket.created_by_id == user.id:
        return 'user', _('Người tạo phiếu')
    if user.is_superuser or (hasattr(user, 'profile') and user.profile.is_admin()):
        return 'tech', _('Quản trị viên')
    if hasattr(user, 'profile') and user.profile.is_technician():
        return 'tech', _('Kỹ thuật viên')
    return 'user', _('Người tạo phiếu')


def _serialize_message(ticket, msg, viewer):
    role_key, role_label = _sender_role_info(ticket, msg.sender)
    local_dt = timezone.localtime(msg.created_at)
    return {
        'id': msg.id,
        'sender_id': msg.sender_id,
        'sender_name': _user_display_name(msg.sender),
        'sender_initials': _user_initials(msg.sender),
        'sender_role_key': role_key,
        'sender_role_label': role_label,
        'is_mine': msg.sender_id == viewer.id,
        'content': msg.content,
        'created_at_iso': local_dt.isoformat(),
        'created_at_display': local_dt.strftime('%H:%M, %d/%m/%Y'),
    }


def _serialize_partner(ticket, viewer):
    partner = ticket.created_by if viewer.id == ticket.assigned_to_id else ticket.assigned_to
    role_key, role_label = _sender_role_info(ticket, partner)
    return {
        'id': partner.id,
        'name': _user_display_name(partner),
        'username': partner.get_username(),
        'initials': _user_initials(partner),
        'role_key': role_key,
        'role_label': role_label,
    }


def get_ticket_chat_unread_count(ticket, user):
    if not ticket.can_chat(user):
        return 0
    read_state = TicketChatReadState.objects.filter(ticket=ticket, user=user).first()
    last_read_id = read_state.last_read_message_id if read_state else 0
    return (
        ticket.chat_messages
        .filter(id__gt=last_read_id)
        .exclude(sender_id=user.id)
        .count()
    )


def _mark_ticket_chat_read(ticket, user, latest_id=None):
    if latest_id is None:
        latest_id = (
            ticket.chat_messages.order_by('-id').values_list('id', flat=True).first()
            or 0
        )
    state, created = TicketChatReadState.objects.get_or_create(
        ticket=ticket,
        user=user,
        defaults={'last_read_message_id': latest_id},
    )
    if not created and latest_id > state.last_read_message_id:
        state.last_read_message_id = latest_id
        state.save(update_fields=['last_read_message_id', 'updated_at'])
    return state.last_read_message_id


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
def ticket_chat_messages(request, ticket_id):
    ticket = get_object_or_404(
        Ticket.objects.select_related(
            'created_by', 'created_by__profile', 'created_by__profile__role',
            'assigned_to', 'assigned_to__profile', 'assigned_to__profile__role',
        ),
        pk=ticket_id,
    )

    if not ticket.can_chat(request.user):
        return JsonResponse(
            {'error': _('Bạn không có quyền truy cập cuộc trò chuyện của phiếu này.')},
            status=403,
        )

    if request.method == 'GET':
        try:
            after_id = max(0, int(request.GET.get('after_id', 0) or 0))
        except (TypeError, ValueError):
            after_id = 0

        mark_read = request.GET.get('mark_read', '').strip().lower() in ('1', 'true', 'yes')
        qs = (
            ticket.chat_messages
            .select_related('sender', 'sender__profile', 'sender__profile__role')
            .filter(id__gt=after_id)
            .order_by('id')
        )
        msg_list = list(qs[:200])
        latest_id = (
            msg_list[-1].id
            if msg_list
            else (ticket.chat_messages.order_by('-id').values_list('id', flat=True).first() or 0)
        )

        if mark_read and latest_id > 0:
            _mark_ticket_chat_read(ticket, request.user, latest_id=latest_id)
            unread_count = 0
        else:
            unread_count = get_ticket_chat_unread_count(ticket, request.user)

        return JsonResponse({
            'ticket_id': ticket.id,
            'ticket_code': ticket.code,
            'ticket_status': ticket.status,
            'is_closed': ticket.status == 'closed',
            'partner': _serialize_partner(ticket, request.user),
            'messages': [_serialize_message(ticket, msg, request.user) for msg in msg_list],
            'last_message_id': latest_id,
            'unread_count': unread_count,
        })

    # POST: Send a new chat message
    content = ''
    if request.content_type and 'application/json' in request.content_type:
        try:
            payload = json.loads(request.body.decode('utf-8') or '{}')
        except (UnicodeDecodeError, json.JSONDecodeError):
            return JsonResponse({'error': _('Dữ liệu gửi lên không hợp lệ.')}, status=400)
        if not isinstance(payload, dict):
            return JsonResponse({'error': _('Dữ liệu gửi lên không hợp lệ.')}, status=400)
        content = str(payload.get('content', '') or '').strip()
    else:
        content = (request.POST.get('content') or '').strip()

    if not content:
        return JsonResponse({'error': _('Vui lòng nhập nội dung tin nhắn.')}, status=400)
    if len(content) > MAX_CHAT_MESSAGE_LENGTH:
        return JsonResponse(
            {'error': _('Tin nhắn không được vượt quá %(limit)s ký tự.') % {'limit': MAX_CHAT_MESSAGE_LENGTH}},
            status=400,
        )

    with transaction.atomic():
        locked_ticket = Ticket.objects.select_for_update().select_related(
            'created_by', 'created_by__profile', 'created_by__profile__role',
            'assigned_to', 'assigned_to__profile', 'assigned_to__profile__role',
        ).get(pk=ticket.pk)
        if not locked_ticket.can_chat(request.user):
            return JsonResponse(
                {'error': _('Bạn không có quyền gửi tin nhắn trong phiếu này.')},
                status=403,
            )
        if locked_ticket.status == 'closed':
            return JsonResponse(
                {'error': _('Phiếu đã đóng, không thể gửi tin nhắn mới.')},
                status=400,
            )
        msg = TicketChatMessage.objects.create(
            ticket=locked_ticket,
            sender=request.user,
            content=content,
        )
        _mark_ticket_chat_read(locked_ticket, request.user, latest_id=msg.id)

    return JsonResponse(
        {
            'message': _serialize_message(locked_ticket, msg, request.user),
            'is_closed': False,
            'last_message_id': msg.id,
        },
        status=201,
    )


@login_required
@require_POST
def ticket_chat_mark_read(request, ticket_id):
    ticket = get_object_or_404(Ticket, pk=ticket_id)
    if not ticket.can_chat(request.user):
        return JsonResponse(
            {'error': _('Bạn không có quyền truy cập cuộc trò chuyện của phiếu này.')},
            status=403,
        )
    latest_id = _mark_ticket_chat_read(ticket, request.user)
    return JsonResponse({
        'ok': True,
        'last_read_message_id': latest_id,
        'unread_count': 0,
    })
