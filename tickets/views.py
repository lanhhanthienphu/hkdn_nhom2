import datetime
import json
import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import DatabaseError, transaction
from django.db.models import Case, Count, IntegerField, Q, Value, When
from django.db.models.functions import Concat
from django.http import FileResponse, Http404, HttpResponseForbidden, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST, require_safe

from accounts.models import Role, UserProfile
from kb.models import Article

from . import demo_store
from .attachment_services import create_ticket_with_attachment
from .forms import IncidentLookupForm, ReplyForm, TicketEditForm, TicketForm
from .incidents import find_active_incident, follow_existing_incident, incident_message
from .locations import load_locations
from .models import Attachment, Comment, IncidentSubscription, Ticket, TicketHistory
from .reporting import ReportFilterForm, report_csv_rows, report_technician_stats, report_time_series
from .resolution_metrics import first_resolution_row, first_resolution_summary, with_first_resolution
from .triage import apply_triage_ordering, classify_ticket_priority

User = get_user_model()
logger = logging.getLogger(__name__)


def is_admin_user(user):
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    return bool(hasattr(user, 'profile') and user.profile.is_admin())


def is_technician_user(user):
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    return bool(hasattr(user, 'profile') and user.profile.is_technician())


def _safe_next_url(request):
    next_url = (request.POST.get('next') or request.GET.get('next') or '').strip()
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return None


def _ticket_status_stats(qs):
    totals = qs.aggregate(
        total=Count('pk'),
        new=Count('pk', filter=Q(status='new')),
        in_progress=Count('pk', filter=Q(status='in_progress')),
        resolved=Count('pk', filter=Q(status='resolved')),
        closed=Count('pk', filter=Q(status='closed')),
    )
    return {
        'total': totals['total'] or 0,
        'new': totals['new'] or 0,
        'in_progress': totals['in_progress'] or 0,
        'resolved': totals['resolved'] or 0,
        'closed': totals['closed'] or 0,
    }


def get_technicians_queryset():
    tech_role_names = [
        'technician', 'admin', 'it support', 'kỹ thuật viên',
        'kythuatvien', 'support', 'quản trị viên', 'quantri'
    ]
    role_filter = Q(is_superuser=True)
    for role_name in tech_role_names:
        role_filter |= Q(profile__role__name__iexact=role_name)
    return User.objects.filter(
        role_filter,
        is_active=True,
    ).distinct().select_related('profile', 'profile__role').order_by('first_name', 'username')


def get_category_stats(base_qs=None):
    """Count each ticket once by its stored category, with an explicit legacy bucket."""
    if base_qs is None:
        base_qs = Ticket.objects.all()

    counts = dict.fromkeys(dict(Ticket.CATEGORY_CHOICES), 0)
    unclassified = 0
    # Clear ordering before grouping and deduplicate possible joins to history/files.
    db_counts = base_qs.order_by().values('category').annotate(count=Count('pk', distinct=True))
    for item in db_counts:
        cat = item['category']
        if cat in counts:
            counts[cat] = item['count']
        else:
            unclassified += item['count']

    labels = [label for _, label in Ticket.CATEGORY_CHOICES]
    data = list(counts.values())
    if unclassified:
        labels.append('Chưa xác định')
        data.append(unclassified)
    return labels, data


def get_network_incident_types_stats(base_qs=None):
    """Compatibility entry point: use the same stored groups as the report."""
    return get_category_stats(base_qs)


def get_category_chart_data(base_qs=None):
    labels, data = get_category_stats(base_qs)
    palette = ['#007888', '#086070', '#F8B828', '#3399A6', '#6D8A90']
    return {
        'labels': labels,
        'data': data,
        'colors': [palette[index % len(palette)] for index in range(len(labels))],
        'has_unclassified': len(labels) > len(Ticket.CATEGORY_CHOICES),
    }



def get_ticket_time_series():
    today = timezone.localdate()

    labels_7d, data_7d = [], []
    for i in range(6, -1, -1):
        day = today - datetime.timedelta(days=i)
        day_start = timezone.make_aware(datetime.datetime.combine(day, datetime.time.min))
        day_end = timezone.make_aware(datetime.datetime.combine(day, datetime.time.max))
        cnt = Ticket.objects.filter(created_at__range=(day_start, day_end)).count()
        labels_7d.append(day.strftime('%d/%m'))
        data_7d.append(cnt)

    labels_30d, data_30d = [], []
    for i in range(29, -1, -1):
        day = today - datetime.timedelta(days=i)
        day_start = timezone.make_aware(datetime.datetime.combine(day, datetime.time.min))
        day_end = timezone.make_aware(datetime.datetime.combine(day, datetime.time.max))
        cnt = Ticket.objects.filter(created_at__range=(day_start, day_end)).count()
        labels_30d.append(day.strftime('%d/%m'))
        data_30d.append(cnt)

    labels_months, data_months = [], []
    for i in range(5, -1, -1):
        m = (today.month - 1 - i) % 12 + 1
        y = today.year + ((today.month - 1 - i) // 12)
        cnt = Ticket.objects.filter(created_at__year=y, created_at__month=m).count()
        labels_months.append(f"T{m:02d}")
        data_months.append(cnt)

    return {
        'days_7': {'labels': labels_7d, 'data': data_7d},
        'days_30': {'labels': labels_30d, 'data': data_30d},
        'months': {'labels': labels_months, 'data': data_months},
    }


@require_GET
@never_cache
def home(request):
    demo_setting = getattr(settings, 'FRONTEND_DEMO_ENABLED', None)
    if demo_setting is True:
        tickets = demo_store.get_tickets(request)
        recent = sorted(tickets, key=lambda t: t['created_at'], reverse=True)[:3]
        return render(request, 'tickets/home.html', {
            'ticket_demo_enabled': True,
            'stats': demo_store.summary(tickets),
            'recent_tickets': [demo_store.present(t) for t in recent],
            'articles': Article.objects.filter(is_published=True).order_by('-updated_at', '-pk')[:3],
        })
    elif demo_setting is False:
        return render(request, 'tickets/home.html', {
            'ticket_demo_enabled': False,
            'stats': {'total': 0, 'new': 0, 'in_progress': 0, 'resolved': 0, 'closed': 0},
            'recent_tickets': [],
            'articles': Article.objects.filter(is_published=True).order_by('-updated_at', '-pk')[:3],
        })

    user = request.user
    if not user.is_authenticated:
        stats = {'total': 0, 'new': 0, 'in_progress': 0, 'resolved': 0, 'closed': 0}
        recent_tickets = []
    else:
        is_tech = hasattr(user, 'profile') and user.profile.is_technician()
        if is_tech or user.is_superuser:
            qs = Ticket.objects.all()
        else:
            qs = Ticket.objects.filter(created_by=user)

        stats = _ticket_status_stats(qs)
        recent_tickets = list(qs.order_by('-created_at', '-pk')[:3])

    return render(request, 'tickets/home.html', {
        'ticket_demo_enabled': False,
        'stats': stats,
        'recent_tickets': recent_tickets,
        'articles': Article.objects.filter(is_published=True).order_by('-updated_at', '-pk')[:3],
    })


@require_GET
@never_cache
def ticket_list(request):
    demo_setting = getattr(settings, 'FRONTEND_DEMO_ENABLED', None)
    if demo_setting is False:
        demo_store.require_demo()
    elif demo_setting is True:
        tickets = demo_store.get_tickets(request)
        stats = demo_store.summary(tickets)
        query = request.GET.get('q', '').strip()[:150]
        status = request.GET.get('status', '')
        category = request.GET.get('category', '')
        priority = request.GET.get('priority', '')
        sort = request.GET.get('sort', 'priority')
        if status not in dict(demo_store.STATUSES):
            status = ''
        if category not in dict(demo_store.CATEGORIES):
            category = ''
        if priority not in dict(demo_store.PRIORITIES):
            priority = ''
        if sort not in ('newest', 'oldest', 'priority'):
            sort = 'newest'
        if query:
            tickets = [t for t in tickets if query.casefold() in
                       f"HD-{t['id']} {t['title']} {t['location']} {t.get('reporter', '')}".casefold()]
        if status:
            tickets = [t for t in tickets if t['status'] == status]
        if category:
            tickets = [t for t in tickets if t['category'] == category]
        if priority:
            tickets = [t for t in tickets if t['priority'] == priority]
        if sort == 'priority':
            ranks = {key: index for index, (key, _) in enumerate(demo_store.PRIORITIES)}
            tickets.sort(key=lambda t: (ranks[t['priority']], t['created_at']), reverse=True)
        else:
            tickets.sort(key=lambda t: t['created_at'], reverse=sort == 'newest')
        page = Paginator([demo_store.present(t) for t in tickets], 5).get_page(request.GET.get('page'))
        params = request.GET.copy()
        params.pop('page', None)
        return render(request, 'tickets/list.html', {
            'page_obj': page, 'stats': stats, 'query': query, 'status': status,
            'category': category, 'sort': sort, 'statuses': demo_store.STATUSES,
            'categories': demo_store.CATEGORIES, 'filter_query': params.urlencode(),
            'priority': priority, 'priorities': demo_store.PRIORITIES,
            'has_filters': bool(query or status or category or priority),
            'ticket_demo_enabled': True,
        })

    user = request.user
    is_tech = hasattr(user, 'profile') and user.profile.is_technician()
    if is_tech or user.is_superuser:
        base_qs = Ticket.objects.select_related('created_by', 'assigned_to').all()
    else:
        base_qs = Ticket.objects.select_related('created_by', 'assigned_to').filter(created_by=user)

    stats = _ticket_status_stats(base_qs)

    query = request.GET.get('q', '').strip()[:150]
    status = request.GET.get('status', '')
    category = request.GET.get('category', '')
    priority = request.GET.get('priority', '')
    sort = request.GET.get('sort', 'priority')

    qs = base_qs
    if status in dict(Ticket.STATUS_CHOICES):
        qs = qs.filter(status=status)
    else:
        status = ''

    if category in dict(Ticket.CATEGORY_CHOICES):
        qs = qs.filter(category=category)
    else:
        category = ''

    if priority in dict(Ticket.PRIORITY_CHOICES):
        qs = qs.filter(priority=priority)
    else:
        priority = ''

    if query:
        qs = qs.alias(reporter_full_name=Concat(
            'created_by__first_name', Value(' '), 'created_by__last_name',
        ))
        q_filter = (
            Q(title__icontains=query) |
            Q(location__icontains=query) |
            Q(created_by__username__icontains=query) |
            Q(created_by__first_name__icontains=query) |
            Q(created_by__last_name__icontains=query) |
            Q(reporter_full_name__icontains=query)
        )
        raw_id = query[3:] if query.upper().startswith('HD-') else query
        # isdigit() also accepts characters such as ², which int() cannot parse.
        if raw_id.isascii() and raw_id.isdecimal():
            ticket_id = int(raw_id)
            if 0 < ticket_id <= 9223372036854775807:
                q_filter |= Q(pk=ticket_id)
        qs = qs.filter(q_filter)

    if sort == 'oldest':
        qs = qs.order_by('created_at', 'pk')
    elif sort == 'newest':
        qs = qs.order_by('-created_at', '-pk')
    else:
        sort = 'priority'
        qs = apply_triage_ordering(qs)

    page = Paginator(qs, 5).get_page(request.GET.get('page'))
    params = request.GET.copy()
    params.pop('page', None)

    return render(request, 'tickets/list.html', {
        'page_obj': page,
        'stats': stats,
        'query': query,
        'status': status,
        'category': category,
        'sort': sort,
        'statuses': Ticket.STATUS_CHOICES,
        'categories': Ticket.CATEGORY_CHOICES,
        'filter_query': params.urlencode(),
        'priority': priority,
        'priorities': Ticket.PRIORITY_CHOICES,
        'has_filters': bool(query or status or category or priority),
        'ticket_demo_enabled': False,
        'followed_incidents': IncidentSubscription.objects.filter(user=user)
            .exclude(group__representative__created_by=user)
            .select_related('group__representative').order_by('-created_at'),
    })


@transaction.non_atomic_requests
@require_http_methods(['GET', 'POST'])
@never_cache
def ticket_create(request):
    demo_setting = getattr(settings, 'FRONTEND_DEMO_ENABLED', None)
    if demo_setting is False:
        demo_store.require_demo()
    elif demo_setting is True:
        tickets = demo_store.get_tickets(request)
        initial = {'location': request.GET.get('location', '')[:100]}
        if request.GET.get('category') in dict(demo_store.CATEGORIES):
            initial['category'] = request.GET['category']
        form = TicketForm(request.POST if request.method == 'POST' else None,
                          request.FILES if request.method == 'POST' else None, initial=initial, demo_mode=True)
        if request.method == 'POST' and form.is_valid():
            if len(tickets) >= demo_store.MAX_TICKETS:
                form.add_error(None, 'Phiên xem thử đã đạt 30 ticket. Hãy mở một phiên trình duyệt mới để thử tiếp.')
            else:
                data = form.cleaned_data
                attachment = data.get('attachment')
                now = timezone.now().isoformat()
                ticket = {
                    'id': max((t['id'] for t in tickets), default=1000) + 1,
                    **{key: data[key] for key in ('title', 'description', 'category', 'location')},
                    'priority': classify_ticket_priority(
                        title=data.get('title', ''),
                        description=data.get('description', ''),
                        category=data.get('category', ''),
                    ),
                    'status': 'new', 'created_at': now, 'replies': [],
                    'reporter': request.user.get_full_name() or request.user.get_username(),
                    'attachment': {'name': attachment.name, 'size': attachment.size} if attachment else None,
                    'events': [{'title': 'Đã tạo ticket xem thử', 'at': now}],
                }
                tickets.append(ticket)
                demo_store.save_tickets(request, tickets)
                messages.success(request, 'Đã tạo ticket xem thử. Yêu cầu này chưa được gửi đến bộ phận kỹ thuật.')
                return redirect('tickets:detail', ticket_id=ticket['id'])
        kb_query = {'network': 'Wi-Fi', 'vpn': 'VPN', 'printer': 'máy in'}.get(form['category'].value(), '')
        return render(request, 'tickets/create.html', {'form': form, 'kb_query': kb_query, 'ticket_demo_enabled': True})

    initial = {'location': request.GET.get('location', '')[:100]}
    if request.GET.get('category') in dict(Ticket.CATEGORY_CHOICES):
        initial['category'] = request.GET['category']

    form = TicketForm(
        request.POST if request.method == 'POST' else None,
        request.FILES if request.method == 'POST' else None,
        initial=initial,
    )

    if request.method == 'POST' and form.is_valid():
        try:
            ticket_data = dict(form.cleaned_data)
            ticket_data['priority'] = classify_ticket_priority(
                title=ticket_data.get('title', ''),
                description=ticket_data.get('description', ''),
                category=ticket_data.get('category', ''),
            )
            ticket = create_ticket_with_attachment(author=request.user, data=ticket_data)
        except ValidationError as exc:
            form.add_error('attachment', exc)
        except (OSError, DatabaseError):
            logger.exception('Could not create ticket for user %s', request.user.pk)
            form.add_error(None, 'Chưa lưu được ticket. Vui lòng thử lại; nếu có tệp đính kèm, hãy chọn lại tệp.')
        else:
            if getattr(ticket, 'incident_duplicate', False):
                messages.info(request, incident_message(ticket) + ' Bạn đang theo dõi phiếu đại diện; không tạo thêm phiếu trùng.')
                return redirect('tickets:progress', ticket_id=ticket.id)
            messages.success(request, 'Đã tạo yêu cầu hỗ trợ thành công. Kỹ thuật viên sẽ tiếp nhận và xử lý.')
            return redirect('tickets:detail', ticket_id=ticket.id)

    kb_query = {'network': 'Wi-Fi', 'vpn': 'VPN', 'printer': 'máy in'}.get(form['category'].value(), '')
    return render(request, 'tickets/create.html', {'form': form, 'kb_query': kb_query, 'ticket_demo_enabled': False})


@login_required
@require_GET
@never_cache
def incident_check(request):
    if getattr(settings, 'FRONTEND_DEMO_ENABLED', None) is not None:
        return JsonResponse({'duplicate': False})
    form = IncidentLookupForm(request.GET)
    if not form.is_valid():
        return JsonResponse({'duplicate': False}, status=400)
    ticket = find_active_incident(form.cleaned_data['category'], form.cleaned_data['location'])
    if not ticket:
        return JsonResponse({'duplicate': False})
    return JsonResponse({'duplicate': True, 'message': incident_message(ticket), 'code': ticket.code})


@transaction.non_atomic_requests
@login_required
@require_POST
@never_cache
def incident_follow(request):
    if getattr(settings, 'FRONTEND_DEMO_ENABLED', None) is not None:
        raise Http404
    form = IncidentLookupForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Hãy chọn nhóm sự cố và vị trí hợp lệ để theo dõi.')
        return redirect('tickets:create')
    try:
        ticket = follow_existing_incident(
            user=request.user, category=form.cleaned_data['category'], location=form.cleaned_data['location'],
        )
    except DatabaseError:
        logger.exception('Could not follow incident for user %s', request.user.pk)
        messages.error(request, 'Chưa đăng ký được tiến trình. Vui lòng thử lại.')
        return redirect('tickets:create')
    if ticket is None:
        messages.info(request, 'Sự cố trước đã kết thúc. Bạn có thể tạo phiếu cho sự cố mới.')
        return redirect('tickets:create')
    messages.info(request, incident_message(ticket) + ' Bạn đã đăng ký theo dõi tiến trình xử lý.')
    return redirect('tickets:progress', ticket_id=ticket.pk)


@login_required
@require_GET
@never_cache
def incident_progress(request, ticket_id):
    original = get_object_or_404(Ticket.all_objects, pk=ticket_id)
    ticket = original.duplicate_of if original.duplicate_of_id else original
    follows = IncidentSubscription.objects.filter(group__representative=ticket, user=request.user).exists()
    if not (ticket.can_view(request.user) or original.can_view(request.user) or follows):
        raise Http404
    if original.duplicate_of_id:
        return redirect('tickets:progress', ticket_id=ticket.pk)
    # Deliberately pass a projection, not a Ticket, to this shared page.
    timeline = [{'status': 'Chờ tiếp nhận', 'at': ticket.created_at}]
    status_labels = dict(Ticket.STATUS_CHOICES)
    for entry in ticket.histories.order_by('created_at', 'pk'):
        if entry.old_status and entry.old_status != entry.new_status:
            timeline.append({'status': status_labels.get(entry.new_status, entry.new_status), 'at': entry.created_at})
    return render(request, 'tickets/incident_progress.html', {
        'incident': {'id': ticket.pk, 'code': ticket.code, 'category': ticket.category_label,
                     'location': ticket.location, 'status': ticket.status,
                     'status_label': ticket.status_label, 'assignee': ticket.assignee_name,
                     'updated_at': ticket.updated_at, 'steps': ticket.steps},
        'timeline': timeline, 'can_open_ticket': ticket.can_view(request.user),
        'reporter_count': IncidentSubscription.objects.filter(group__representative=ticket).count(),
    })


@require_http_methods(['GET', 'POST'])
@never_cache
def ticket_detail(request, ticket_id):
    demo_setting = getattr(settings, 'FRONTEND_DEMO_ENABLED', None)
    if demo_setting is False:
        demo_store.require_demo()
    elif demo_setting is True:
        tickets = demo_store.get_tickets(request)
        ticket = next((t for t in tickets if t['id'] == ticket_id), None)
        if ticket is None:
            return render(request, '404.html', {
                'error_message': 'Ticket này không tồn tại trong phiên của bạn hoặc phiên xem thử trước đó đã kết thúc.',
            }, status=404)
        form = ReplyForm(request.POST if request.method == 'POST' else None)
        if request.method == 'POST' and form.is_valid():
            if ticket['status'] == 'closed':
                form.add_error(None, 'Ticket đã đóng, không thể thêm phản hồi.')
            elif len(ticket['replies']) >= demo_store.MAX_REPLIES:
                form.add_error(None, 'Ticket xem thử đã đạt giới hạn 30 phản hồi.')
            else:
                ticket['replies'].append({'author': 'Bạn', 'role': 'user',
                                          'content': form.cleaned_data['content'],
                                          'at': timezone.now().isoformat()})
                demo_store.save_tickets(request, tickets)
                messages.success(request, 'Đã thêm phản hồi xem thử. Nội dung chưa được gửi đến kỹ thuật viên.')
                return redirect(reverse('tickets:detail', args=[ticket_id]) + '#conversation')
        return render(request, 'tickets/detail.html', {'ticket': demo_store.present(ticket), 'form': form, 'ticket_demo_enabled': True})

    ticket = Ticket.all_objects.select_related('created_by', 'created_by__profile', 'assigned_to', 'assigned_to__profile', 'duplicate_of').filter(id=ticket_id).first()
    if ticket:
        representative = ticket.duplicate_of if ticket.duplicate_of_id else ticket
        follows = IncidentSubscription.objects.filter(group__representative=representative, user=request.user).exists()
        if (ticket.duplicate_of_id and (ticket.can_view(request.user) or follows)) or (follows and not ticket.can_view(request.user)):
            return redirect('tickets:progress', ticket_id=representative.pk)
    if ticket is None or not ticket.can_view(request.user):
        return render(request, '404.html', {
            'error_message': 'Ticket này không tồn tại hoặc bạn không có quyền xem.',
        }, status=404)

    form = ReplyForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                locked_ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)
                if locked_ticket.status == 'closed':
                    ticket.status = 'closed'
                    form.add_error(None, 'Ticket đã đóng, không thể thêm phản hồi.')
                else:
                    Comment.objects.create(
                        ticket=locked_ticket,
                        user=request.user,
                        content=form.cleaned_data['content'],
                    )
        except DatabaseError:
            logger.exception('Could not save reply for ticket %s', ticket.pk)
            form.add_error(None, 'Chưa gửi được phản hồi. Nội dung của bạn vẫn được giữ bên dưới; vui lòng thử lại.')
        else:
            if not form.errors:
                messages.success(request, 'Đã thêm phản hồi thành công.')
                return redirect(reverse('tickets:detail', args=[ticket_id]) + '#conversation')

    user_admin = is_admin_user(request.user)
    user_tech = is_technician_user(request.user)
    technicians = get_technicians_queryset() if user_admin else []
    histories = ticket.histories.select_related('changed_by', 'assigned_to').order_by('created_at')

    return render(request, 'tickets/detail.html', {
        'ticket': ticket,
        'form': form,
        'ticket_demo_enabled': False,
        'attachments': ticket.attachments.all(),
        'technicians': technicians,
        'histories': histories,
        'user_is_admin': user_admin,
        'user_is_tech': user_tech,
        'can_assign': user_admin and ticket.status != 'closed',
        'can_unassign': user_admin and ticket.assigned_to_id is not None and ticket.status != 'closed',
        'can_claim': (user_tech and not user_admin and ticket.assigned_to_id != request.user.id and ticket.status != 'closed'),
        'can_change_status': user_admin or user_tech or (ticket.created_by_id == request.user.id and ticket.status != 'closed' and not ticket.has_other_reporters),
        'can_edit': ticket.can_edit(request.user),
        'can_delete': ticket.can_delete(request.user),
        'statuses': Ticket.STATUS_CHOICES,
        'incident_reporter_count': IncidentSubscription.objects.filter(group__representative=ticket).count(),
    })


@require_http_methods(['GET', 'POST'])
@never_cache
def ticket_edit(request, ticket_id):
    if getattr(settings, 'FRONTEND_DEMO_ENABLED', None) in (True, False):
        raise Http404('Chỉnh sửa ticket không khả dụng trong chế độ xem thử.')

    ticket = Ticket.objects.select_related('created_by', 'assigned_to').filter(id=ticket_id).first()
    if ticket is None or not ticket.can_view(request.user):
        return render(request, '404.html', {
            'error_message': 'Ticket này không tồn tại hoặc bạn không có quyền xem.',
        }, status=404)

    if not ticket.can_edit(request.user):
        return HttpResponseForbidden('Bạn không có quyền chỉnh sửa ticket này ở trạng thái hiện tại.')

    initial = {
        'title': ticket.title,
        'category': ticket.category,
        'priority': ticket.priority,
        'location': ticket.location,
        'description': ticket.description,
    }
    form = TicketEditForm(request.POST if request.method == 'POST' else None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        try:
            changed = ticket.update_details(data=form.cleaned_data, by=request.user)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            if changed:
                messages.success(request, f'Đã cập nhật thông tin ticket {ticket.code}.')
            else:
                messages.info(request, 'Không có thông tin nào thay đổi.')
            return redirect('tickets:detail', ticket_id=ticket.id)

    return render(request, 'tickets/edit.html', {
        'ticket': ticket,
        'form': form,
        'ticket_demo_enabled': False,
    })


@require_POST
@never_cache
def ticket_delete(request, ticket_id):
    if getattr(settings, 'FRONTEND_DEMO_ENABLED', None) in (True, False):
        raise Http404('Xóa ticket không khả dụng trong chế độ xem thử.')

    if not request.user.is_authenticated:
        return HttpResponseForbidden('Vui lòng đăng nhập.')

    ticket = Ticket.objects.filter(id=ticket_id).first()
    if ticket is None or not ticket.can_view(request.user):
        raise Http404('Không tìm thấy ticket.')

    if not ticket.can_delete(request.user):
        return HttpResponseForbidden('Bạn không có quyền xóa ticket này ở trạng thái hiện tại.')

    code = ticket.code
    with transaction.atomic():
        ticket = ticket.locked_current()
        if not ticket.can_delete(request.user):
            return HttpResponseForbidden('Phiếu đại diện đang được nhiều người theo dõi, không thể xóa.')
        ticket.delete()
    messages.success(request, f'Đã xóa ticket {code} thành công.')

    next_url = _safe_next_url(request)
    if next_url:
        return redirect(next_url)
    return redirect('tickets:list')


@never_cache
@login_required
@require_safe
def attachment_download(request, ticket_id, attachment_id):
    if getattr(settings, 'FRONTEND_DEMO_ENABLED', None) in (True, False):
        raise Http404('Tệp không có trong chế độ xem thử.')
    attachment = get_object_or_404(
        Attachment.objects.select_related('ticket', 'ticket__created_by', 'ticket__assigned_to'),
        pk=attachment_id, ticket_id=ticket_id,
    )
    if not attachment.ticket.can_view(request.user):
        raise Http404('Không tìm thấy tệp đính kèm.')
    try:
        stream = attachment.file.open('rb')
    except FileNotFoundError:
        raise Http404('Nội dung tệp không còn trên máy chủ.') from None
    response = FileResponse(
        stream, as_attachment=True, filename=attachment.original_name,
        content_type='application/octet-stream',
    )
    response['X-Content-Type-Options'] = 'nosniff'
    return response


@login_required
@never_cache
@require_safe
def management_view(request):
    if not is_admin_user(request.user):
        return HttpResponseForbidden('Bạn không có quyền truy cập trang cấu hình và quản lý.')

    tab = request.GET.get('tab', 'users').strip()
    if tab not in ('users', 'categories', 'departments'):
        tab = 'users'

    query = request.GET.get('q', '').strip()[:150]
    role_filter = request.GET.get('role', '').strip()
    active_filter = request.GET.get('active', '').strip()
    department_filter = request.GET.get('department', '').strip()

    all_users_qs = User.objects.select_related('profile', 'profile__role').all()
    user_totals = all_users_qs.aggregate(
        total=Count('pk', distinct=True),
        active=Count('pk', filter=Q(is_active=True), distinct=True),
        inactive=Count('pk', filter=Q(is_active=False), distinct=True),
        verified=Count('pk', filter=Q(profile__email_verified=True), distinct=True),
    )

    users_qs = all_users_qs.annotate(
        created_ticket_count=Count('created_tickets', distinct=True),
        assigned_ticket_count=Count('assigned_tickets', distinct=True),
    ).order_by('-is_active', 'username')

    if query:
        users_qs = users_qs.alias(full_name=Concat('first_name', Value(' '), 'last_name')).filter(
            Q(username__icontains=query)
            | Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(full_name__icontains=query)
            | Q(email__icontains=query)
            | Q(profile__department__icontains=query)
            | Q(profile__phone__icontains=query)
        )

    if role_filter == 'none':
        users_qs = users_qs.filter(Q(profile__isnull=True) | Q(profile__role__isnull=True), is_superuser=False)
    elif role_filter == 'superuser':
        users_qs = users_qs.filter(is_superuser=True)
    elif role_filter:
        try:
            users_qs = users_qs.filter(profile__role_id=int(role_filter))
        except (TypeError, ValueError):
            role_filter = ''

    if active_filter == '1':
        users_qs = users_qs.filter(is_active=True)
    elif active_filter == '0':
        users_qs = users_qs.filter(is_active=False)
    else:
        active_filter = ''

    if department_filter == '__empty__':
        users_qs = users_qs.filter(Q(profile__isnull=True) | Q(profile__department=''))
    elif department_filter:
        users_qs = users_qs.filter(profile__department=department_filter)

    users_page_obj = Paginator(users_qs, 15).get_page(request.GET.get('page'))
    params = request.GET.copy()
    params.pop('page', None)
    params.pop('tab', None)

    roles = list(Role.objects.annotate(user_count=Count('user_profiles', distinct=True)).order_by('id'))
    no_role_users_count = User.objects.filter(
        Q(profile__isnull=True) | Q(profile__role__isnull=True),
        is_superuser=False,
    ).count()

    # Category aggregation from real Ticket records
    category_counts = {
        row['category']: row
        for row in Ticket.objects.order_by().values('category').annotate(
            total=Count('pk', distinct=True),
            open_count=Count('pk', filter=Q(status='new'), distinct=True),
            in_progress_count=Count('pk', filter=Q(status='in_progress'), distinct=True),
            resolved_count=Count('pk', filter=Q(status__in=['resolved', 'closed']), distinct=True),
        )
    }
    category_rows = []
    known_categories = dict(Ticket.CATEGORY_CHOICES)
    for key, label in Ticket.CATEGORY_CHOICES:
        row = category_counts.get(key, {})
        category_rows.append({
            'key': key,
            'label': label,
            'total': row.get('total', 0),
            'open_count': row.get('open_count', 0),
            'in_progress_count': row.get('in_progress_count', 0),
            'resolved_count': row.get('resolved_count', 0),
        })

    unclassified_category_count = sum(
        row['total'] for cat, row in category_counts.items() if cat not in known_categories
    )

    # Department aggregation from real UserProfile records
    department_rows = list(
        UserProfile.objects.exclude(department='').values('department').annotate(
            user_count=Count('pk', distinct=True),
            active_count=Count('pk', filter=Q(user__is_active=True), distinct=True),
            staff_count=Count(
                'pk',
                filter=Q(user__is_superuser=True)
                | Q(role__name__iexact='admin')
                | Q(role__name__iexact='technician')
                | Q(role__name__iexact='it support')
                | Q(role__name__iexact='support'),
                distinct=True,
            ),
        ).order_by('-user_count', 'department')
    )
    department_names = [row['department'] for row in department_rows]
    no_department_count = User.objects.filter(Q(profile__isnull=True) | Q(profile__department='')).count()

    locations_data = load_locations()
    campuses_map = {item['id']: item for item in locations_data.get('campuses', [])}
    buildings_map = {item['id']: item for item in locations_data.get('buildings', [])}
    room_rows = []
    for room in locations_data.get('rooms', []):
        building = buildings_map.get(room.get('building_id'), {})
        campus = campuses_map.get(building.get('campus_id'), {})
        room_rows.append({
            'campus_name': campus.get('name', ''),
            'building_name': building.get('name', ''),
            'code': room.get('code', ''),
            'name': room.get('name', ''),
        })

    return render(request, 'tickets/management.html', {
        'active_tab': tab,
        'query': query,
        'role_filter': role_filter,
        'active_filter': active_filter,
        'department_filter': department_filter,
        'has_user_filters': bool(query or role_filter or active_filter or department_filter),
        'filter_query': params.urlencode(),
        'user_totals': user_totals,
        'users_page_obj': users_page_obj,
        'roles': roles,
        'no_role_users_count': no_role_users_count,
        'category_rows': category_rows,
        'unclassified_category_count': unclassified_category_count,
        'total_tickets_count': Ticket.objects.count(),
        'department_rows': department_rows,
        'department_names': department_names,
        'no_department_count': no_department_count,
        'room_rows': room_rows,
        'campuses_count': len(locations_data.get('campuses', [])),
        'buildings_count': len(locations_data.get('buildings', [])),
    })


@require_POST
@never_cache
def ticket_assign(request, ticket_id):
    user = request.user
    if not user.is_authenticated:
        return HttpResponseForbidden("Vui lòng đăng nhập.")

    is_admin = is_admin_user(user)
    is_tech = is_technician_user(user)
    if not (is_tech or is_admin):
        return HttpResponseForbidden("Bạn không có quyền phân công sự cố.")

    ticket = get_object_or_404(Ticket, id=ticket_id)
    tech_id = request.POST.get('technician_id')
    note = request.POST.get('note', '').strip()

    try:
        tech_id = int(tech_id)
        if tech_id <= 0 or tech_id > 9223372036854775807:
            raise ValueError
    except (TypeError, ValueError):
        raise Http404('Không tìm thấy kỹ thuật viên.')

    tech = get_object_or_404(User, id=tech_id)

    # Requirement 2.2: Không cho phép kỹ thuật viên tự ý phân công Ticket cho người khác nếu không có quyền Admin.
    if is_tech and not is_admin and tech.id != user.id:
        return HttpResponseForbidden("Kỹ thuật viên không có quyền phân công ticket cho người khác.")
    try:
        changed = ticket.assign_technician(tech, by=user, note=note)
    except ValidationError as error:
        messages.error(request, ' '.join(error.messages))
    else:
        if changed:
            messages.success(request, f"Đã phân công ticket cho kỹ thuật viên {tech.get_full_name() or tech.username}.")
        else:
            messages.info(request, 'Ticket đã được phân công cho người này.')

    next_url = _safe_next_url(request)
    if next_url:
        return redirect(next_url)
    return redirect('tickets:detail', ticket_id=ticket.id)


@require_POST
@never_cache
def ticket_unassign(request, ticket_id):
    user = request.user
    if not user.is_authenticated:
        return HttpResponseForbidden("Vui lòng đăng nhập.")
    if not is_admin_user(user):
        return HttpResponseForbidden("Chỉ quản trị viên mới có quyền bỏ phân công kỹ thuật viên.")

    ticket = get_object_or_404(Ticket, id=ticket_id)
    note = request.POST.get('note', '').strip()
    try:
        changed = ticket.unassign_technician(by=user, note=note)
    except ValidationError as error:
        messages.error(request, ' '.join(error.messages))
    else:
        if changed:
            messages.success(request, 'Đã bỏ phân công kỹ thuật viên.')
        else:
            messages.info(request, 'Ticket hiện chưa có kỹ thuật viên phụ trách.')

    next_url = _safe_next_url(request)
    if next_url:
        return redirect(next_url)
    return redirect('tickets:detail', ticket_id=ticket.id)


@require_POST
@never_cache
def ticket_change_status(request, ticket_id):
    user = request.user
    if not user.is_authenticated:
        return HttpResponseForbidden("Vui lòng đăng nhập.")

    ticket = get_object_or_404(Ticket, id=ticket_id)
    is_admin = is_admin_user(user)
    is_tech = is_technician_user(user)
    is_creator = ticket.created_by_id == user.id

    new_status = request.POST.get('status', '').strip()
    if new_status == 'open':
        new_status = 'new'
    if new_status not in dict(Ticket.STATUS_CHOICES):
        return HttpResponseForbidden("Trạng thái không hợp lệ.")

    if not (is_admin or is_tech or (is_creator and new_status == 'closed' and not ticket.has_other_reporters)):
        return HttpResponseForbidden("Bạn không có quyền thay đổi trạng thái ticket này.")

    note = request.POST.get('note', '').strip()
    try:
        changed = ticket.change_status(new_status, by=user, note=note)
    except ValidationError as error:
        messages.error(request, ' '.join(error.messages))
    else:
        if changed:
            messages.success(request, f"Đã cập nhật trạng thái thành {ticket.status_label}.")
        else:
            messages.info(request, 'Trạng thái ticket không thay đổi.')

    next_url = _safe_next_url(request)
    if next_url:
        return redirect(next_url)
    return redirect('tickets:detail', ticket_id=ticket.id)


@login_required
@never_cache
def dashboard_dispatcher(request):
    user = request.user
    if is_admin_user(user):
        return redirect('tickets:admin_dashboard')
    elif is_technician_user(user):
        return redirect('tickets:technician_dashboard')
    return redirect('tickets:home')


@login_required
@never_cache
def admin_dashboard(request):
    user = request.user
    if not is_admin_user(user):
        return HttpResponseForbidden("Bạn không có quyền truy cập Dashboard Quản trị viên.")

    base_qs = Ticket.objects.select_related('created_by', 'assigned_to').all()

    # 1. Thống kê tổng quan thẻ cards
    stats = {
        'total': base_qs.count(),
        'open': base_qs.filter(status='new').count(),
        'in_progress': base_qs.filter(status='in_progress').count(),
        'resolved': base_qs.filter(status='resolved').count(),
        'closed': base_qs.filter(status='closed').count(),
    }

    # Thống kê theo mức độ ưu tiên
    priority_stats = {
        'urgent': base_qs.filter(priority='urgent').count(),
        'high': base_qs.filter(priority='high').count(),
        'normal': base_qs.filter(priority='normal').count(),
        'low': base_qs.filter(priority='low').count(),
    }

    # Count stored groups once per ticket, consistently with the report page.
    category_chart = get_category_chart_data(base_qs)

    # Time series cho biểu đồ xu hướng (Biểu đồ 3)
    time_series = get_ticket_time_series()

    # Dữ liệu chuẩn bị cho 4 Chart.js
    chart_data = {
        'status': {
            'labels': ['Open – Mới tiếp nhận', 'In Progress – Đang xử lý', 'Resolved – Đã giải quyết', 'Closed – Đã đóng'],
            'data': [stats['open'], stats['in_progress'], stats['resolved'], stats['closed']],
            'colors': ['#007888', '#F8B828', '#086070', '#8DA5A9'],
        },
        'priority': {
            'labels': ['Low – Thấp', 'Medium – Trung bình', 'High – Cao', 'Critical – Nghiêm trọng'],
            'data': [priority_stats['low'], priority_stats['normal'], priority_stats['high'], priority_stats['urgent']],
            'colors': ['#8DA5A9', '#007888', '#F8B828', '#005C68'],
        },
        'category': category_chart,
        'time_series': time_series,
        'has_data': stats['total'] > 0,
    }

    # 2. Bộ lọc và danh sách Ticket mới nhất
    qs = base_qs
    query = request.GET.get('q', '').strip()[:150]
    status = request.GET.get('status', '').strip()
    priority = request.GET.get('priority', '').strip()
    technician_id = request.GET.get('technician', '').strip()
    date_filter = request.GET.get('date_range', '').strip()
    date_from = request.GET.get('date_from', '').strip()
    date_to = request.GET.get('date_to', '').strip()
    sort = request.GET.get('sort', 'priority')

    if status in dict(Ticket.STATUS_CHOICES):
        qs = qs.filter(status=status)
    elif status == 'open':
        qs = qs.filter(status='new')

    if priority in dict(Ticket.PRIORITY_CHOICES):
        qs = qs.filter(priority=priority)

    if technician_id == 'unassigned':
        qs = qs.filter(assigned_to__isnull=True)
    elif technician_id:
        try:
            t_id = int(technician_id)
            qs = qs.filter(assigned_to_id=t_id)
        except (ValueError, TypeError):
            pass

    # Lọc theo ngày tạo
    today = timezone.localdate()
    if date_filter == 'today':
        qs = qs.filter(created_at__date=today)
    elif date_filter == '7days':
        qs = qs.filter(created_at__gte=timezone.now() - datetime.timedelta(days=7))
    elif date_filter == '30days':
        qs = qs.filter(created_at__gte=timezone.now() - datetime.timedelta(days=30))
    elif date_filter == 'month':
        qs = qs.filter(created_at__year=today.year, created_at__month=today.month)
    elif date_from or date_to:
        if date_from:
            try:
                df = datetime.datetime.strptime(date_from, '%Y-%m-%d').date()
                qs = qs.filter(created_at__date__gte=df)
            except ValueError:
                pass
        if date_to:
            try:
                dt = datetime.datetime.strptime(date_to, '%Y-%m-%d').date()
                qs = qs.filter(created_at__date__lte=dt)
            except ValueError:
                pass

    if query:
        qs = qs.alias(reporter_full_name=Concat(
            'created_by__first_name', Value(' '), 'created_by__last_name',
        ))
        q_filter = (
            Q(title__icontains=query) |
            Q(location__icontains=query) |
            Q(created_by__username__icontains=query) |
            Q(created_by__first_name__icontains=query) |
            Q(created_by__last_name__icontains=query) |
            Q(reporter_full_name__icontains=query)
        )
        raw_id = query[3:] if query.upper().startswith('HD-') else query
        if raw_id.isascii() and raw_id.isdecimal():
            ticket_id = int(raw_id)
            if 0 < ticket_id <= 9223372036854775807:
                q_filter |= Q(pk=ticket_id)
        qs = qs.filter(q_filter)

    if sort == 'oldest':
        qs = qs.order_by('created_at', 'pk')
    elif sort == 'priority':
        qs = qs.annotate(
            priority_rank=Case(
                When(priority='urgent', then=Value(4)),
                When(priority='high', then=Value(3)),
                When(priority='normal', then=Value(2)),
                When(priority='low', then=Value(1)),
                default=Value(0),
                output_field=IntegerField(),
            )
        ).order_by('-priority_rank', '-created_at', '-pk')
    else:
        sort = 'newest'
        qs = qs.order_by('-created_at', '-pk')

    page = Paginator(qs, 10).get_page(request.GET.get('page'))
    params = request.GET.copy()
    params.pop('page', None)

    technicians = get_technicians_queryset()
    recent_activities = list(
        TicketHistory.objects.filter(ticket__duplicate_of__isnull=True)
        .select_related('ticket', 'changed_by', 'assigned_to')
        .order_by('-created_at', '-pk')[:6]
    )

    return render(request, 'tickets/admin_dashboard.html', {
        'page_obj': page,
        'stats': stats,
        'priority_stats': priority_stats,
        'chart_data_json': json.dumps(chart_data),
        'chart_data': chart_data,
        'recent_activities': recent_activities,
        'query': query,
        'status': status,
        'priority': priority,
        'technician_id': technician_id,
        'date_filter': date_filter,
        'date_from': date_from,
        'date_to': date_to,
        'sort': sort,
        'statuses': Ticket.STATUS_CHOICES,
        'priorities': Ticket.PRIORITY_CHOICES,
        'technicians': technicians,
        'filter_query': params.urlencode(),
        'has_filters': bool(query or status or priority or technician_id or date_filter or date_from or date_to),
    })


@login_required
@never_cache
def technician_dashboard(request):
    user = request.user
    if not is_technician_user(user):
        return HttpResponseForbidden("Bạn không có quyền truy cập Dashboard Kỹ thuật viên.")

    base_qs = Ticket.objects.select_related('created_by', 'assigned_to').filter(assigned_to=user)

    stats = {
        'total': base_qs.count(),
        'open': base_qs.filter(status='new').count(),
        'in_progress': base_qs.filter(status='in_progress').count(),
        'resolved': base_qs.filter(status='resolved').count(),
        'closed': base_qs.filter(status='closed').count(),
    }

    qs = base_qs
    query = request.GET.get('q', '').strip()[:150]
    status = request.GET.get('status', '').strip()
    priority = request.GET.get('priority', '').strip()
    date_filter = request.GET.get('date_range', '').strip()
    sort = request.GET.get('sort', 'priority')

    if status in dict(Ticket.STATUS_CHOICES):
        qs = qs.filter(status=status)
    elif status == 'open':
        qs = qs.filter(status='new')

    if priority in dict(Ticket.PRIORITY_CHOICES):
        qs = qs.filter(priority=priority)

    today = timezone.localdate()
    if date_filter == 'today':
        qs = qs.filter(created_at__date=today)
    elif date_filter == '7days':
        qs = qs.filter(created_at__gte=timezone.now() - datetime.timedelta(days=7))
    elif date_filter == '30days':
        qs = qs.filter(created_at__gte=timezone.now() - datetime.timedelta(days=30))

    if query:
        qs = qs.alias(reporter_full_name=Concat(
            'created_by__first_name', Value(' '), 'created_by__last_name',
        ))
        q_filter = (
            Q(title__icontains=query) |
            Q(location__icontains=query) |
            Q(created_by__username__icontains=query) |
            Q(reporter_full_name__icontains=query)
        )
        raw_id = query[3:] if query.upper().startswith('HD-') else query
        if raw_id.isascii() and raw_id.isdecimal():
            ticket_id = int(raw_id)
            if 0 < ticket_id <= 9223372036854775807:
                q_filter |= Q(pk=ticket_id)
        qs = qs.filter(q_filter)

    if sort == 'oldest':
        qs = qs.order_by('created_at', 'pk')
    elif sort == 'priority':
        qs = qs.annotate(
            priority_rank=Case(
                When(priority='urgent', then=Value(4)),
                When(priority='high', then=Value(3)),
                When(priority='normal', then=Value(2)),
                When(priority='low', then=Value(1)),
                default=Value(0),
                output_field=IntegerField(),
            )
        ).order_by('-priority_rank', '-created_at', '-pk')
    else:
        sort = 'newest'
        qs = qs.order_by('-created_at', '-pk')

    page = Paginator(qs, 10).get_page(request.GET.get('page'))
    params = request.GET.copy()
    params.pop('page', None)

    return render(request, 'tickets/technician_dashboard.html', {
        'page_obj': page,
        'stats': stats,
        'query': query,
        'status': status,
        'priority': priority,
        'date_filter': date_filter,
        'sort': sort,
        'statuses': Ticket.STATUS_CHOICES,
        'priorities': Ticket.PRIORITY_CHOICES,
        'filter_query': params.urlencode(),
        'has_filters': bool(query or status or priority or date_filter),
    })


def _report_scope(request):
    # Include historical assignees, even if their account is now inactive.
    technicians = list(User.objects.filter(
        Q(pk__in=get_technicians_queryset().values('pk')) | Q(assigned_tickets__isnull=False)
    ).distinct().select_related('profile').order_by('first_name', 'username'))
    form = ReportFilterForm(request.GET, technicians=technicians)
    base_qs = Ticket.objects.select_related('created_by', 'assigned_to').all()
    queryset = form.filter_queryset(base_qs) if form.is_valid() else base_qs.none()
    return form, queryset, technicians


def _report_context(form, base_qs, technicians, resolution_page=None):
    totals = base_qs.aggregate(
        total=Count('pk'), unassigned=Count('pk', filter=Q(assigned_to__isnull=True)),
        **{f'status_{key}': Count('pk', filter=Q(status=key)) for key, _ in Ticket.STATUS_CHOICES},
        **{f'priority_{key}': Count('pk', filter=Q(priority=key)) for key, _ in Ticket.PRIORITY_CHOICES},
    )

    stats = {
        'total': totals['total'], 'unassigned': totals['unassigned'],
        'open': totals['status_new'], 'in_progress': totals['status_in_progress'],
        'resolved': totals['status_resolved'], 'closed': totals['status_closed'],
        'completed': totals['status_resolved'] + totals['status_closed'],
    }

    priority_stats = {key: totals[f'priority_{key}'] for key, _ in Ticket.PRIORITY_CHOICES}

    category_chart = get_category_chart_data(base_qs)
    valid = form.is_valid()
    today = timezone.localdate()
    start = form.cleaned_data.get('date_from') if valid else None
    anchor = (form.cleaned_data.get('date_to') or max(today, start or today)) if valid else today
    time_series = report_time_series(base_qs, anchor=anchor)

    chart_data = {
        'status': {
            'labels': ['Chờ xử lý (Open)', 'Đang xử lý (In Progress)', 'Đã giải quyết (Resolved)', 'Đã đóng (Closed)'],
            'data': [stats['open'], stats['in_progress'], stats['resolved'], stats['closed']],
            'colors': ['#007888', '#F8B828', '#086070', '#8DA5A9'],
        },
        'priority': {
            'labels': ['Thấp (Low)', 'Bình thường (Normal)', 'Cao (High)', 'Khẩn cấp (Critical)'],
            'data': [priority_stats['low'], priority_stats['normal'], priority_stats['high'], priority_stats['urgent']],
            'colors': ['#8DA5A9', '#007888', '#F8B828', '#005C68'],
        },
        'category': category_chart,
        'time_series': time_series,
    }

    selected = form.cleaned_data.get('technician', '') if valid else ''
    resolution_tickets = with_first_resolution(base_qs).order_by('-created_at', '-pk')
    resolution_stats = first_resolution_summary(resolution_tickets)
    resolution_page_obj = Paginator(resolution_tickets, 10).get_page(resolution_page)
    return {
        'report_form': form,
        'report_filters_valid': valid,
        'report_filter_query': form.query_string(),
        'report_timezone': timezone.get_current_timezone_name(),
        'report_anchor': anchor,
        'stats': stats,
        'priority_stats': priority_stats,
        'chart_data_json': json.dumps(chart_data),
        'chart_data': chart_data,
        'tech_stats': report_technician_stats(base_qs, technicians, selected),
        'resolution_stats': resolution_stats,
        'resolution_page_obj': resolution_page_obj,
        'resolution_rows': [first_resolution_row(ticket) for ticket in resolution_page_obj],
    }


@login_required
@never_cache
@require_safe
def reports_view(request):
    if not (is_admin_user(request.user) or is_technician_user(request.user)):
        return HttpResponseForbidden('Bạn không có quyền truy cập trang báo cáo thống kê.')
    form, queryset, technicians = _report_scope(request)
    context = _report_context(form, queryset, technicians, request.GET.get('resolution_page'))
    return render(request, 'tickets/reports.html', context,
                  status=200 if form.is_valid() else 400)


@login_required
@never_cache
@require_safe
def reports_export_csv(request):
    if not (is_admin_user(request.user) or is_technician_user(request.user)):
        return HttpResponseForbidden('Bạn không có quyền xuất báo cáo thống kê.')
    form, queryset, technicians = _report_scope(request)
    if not form.is_valid():
        return render(request, 'tickets/reports.html', _report_context(form, queryset, technicians), status=400)
    filename = f'helpdesk-tickets-{timezone.localtime():%Y%m%d-%H%M%S}.csv'
    response = StreamingHttpResponse(
        report_csv_rows(queryset, zone=timezone.get_current_timezone()), content_type='text/csv; charset=utf-8',
        headers={'Content-Disposition': f'attachment; filename="{filename}"'},
    )
    response['X-Content-Type-Options'] = 'nosniff'
    return response


@login_required
@never_cache
@require_safe
def management_view(request):
    if not is_admin_user(request.user):
        return HttpResponseForbidden('Bạn không có quyền truy cập trang cấu hình và quản lý.')

    tab = request.GET.get('tab', 'users').strip()
    if tab not in ('users', 'categories', 'departments'):
        tab = 'users'

    query = request.GET.get('q', '').strip()[:150]
    role_filter = request.GET.get('role', '').strip()
    active_filter = request.GET.get('active', '').strip()
    department_filter = request.GET.get('department', '').strip()

    all_users_qs = User.objects.select_related('profile', 'profile__role').all()
    user_totals = all_users_qs.aggregate(
        total=Count('pk', distinct=True),
        active=Count('pk', filter=Q(is_active=True), distinct=True),
        inactive=Count('pk', filter=Q(is_active=False), distinct=True),
        verified=Count('pk', filter=Q(profile__email_verified=True), distinct=True),
    )

    users_qs = all_users_qs.annotate(
        created_ticket_count=Count('created_tickets', distinct=True),
        assigned_ticket_count=Count('assigned_tickets', distinct=True),
    ).order_by('-is_active', 'username')

    if query:
        users_qs = users_qs.alias(full_name=Concat('first_name', Value(' '), 'last_name')).filter(
            Q(username__icontains=query)
            | Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(full_name__icontains=query)
            | Q(email__icontains=query)
            | Q(profile__department__icontains=query)
            | Q(profile__phone__icontains=query)
        )

    if role_filter == 'none':
        users_qs = users_qs.filter(Q(profile__isnull=True) | Q(profile__role__isnull=True), is_superuser=False)
    elif role_filter == 'superuser':
        users_qs = users_qs.filter(is_superuser=True)
    elif role_filter:
        try:
            users_qs = users_qs.filter(profile__role_id=int(role_filter))
        except (TypeError, ValueError):
            role_filter = ''

    if active_filter == '1':
        users_qs = users_qs.filter(is_active=True)
    elif active_filter == '0':
        users_qs = users_qs.filter(is_active=False)
    else:
        active_filter = ''

    if department_filter == '__empty__':
        users_qs = users_qs.filter(Q(profile__isnull=True) | Q(profile__department=''))
    elif department_filter:
        users_qs = users_qs.filter(profile__department=department_filter)

    users_page_obj = Paginator(users_qs, 15).get_page(request.GET.get('page'))
    params = request.GET.copy()
    params.pop('page', None)
    params.pop('tab', None)

    roles = list(Role.objects.annotate(user_count=Count('user_profiles', distinct=True)).order_by('id'))
    no_role_users_count = User.objects.filter(
        Q(profile__isnull=True) | Q(profile__role__isnull=True),
        is_superuser=False,
    ).count()

    # Category aggregation from real Ticket records
    category_counts = {
        row['category']: row
        for row in Ticket.objects.order_by().values('category').annotate(
            total=Count('pk', distinct=True),
            open_count=Count('pk', filter=Q(status='new'), distinct=True),
            in_progress_count=Count('pk', filter=Q(status='in_progress'), distinct=True),
            resolved_count=Count('pk', filter=Q(status__in=['resolved', 'closed']), distinct=True),
        )
    }
    category_rows = []
    known_categories = dict(Ticket.CATEGORY_CHOICES)
    for key, label in Ticket.CATEGORY_CHOICES:
        row = category_counts.get(key, {})
        category_rows.append({
            'key': key,
            'label': label,
            'total': row.get('total', 0),
            'open_count': row.get('open_count', 0),
            'in_progress_count': row.get('in_progress_count', 0),
            'resolved_count': row.get('resolved_count', 0),
        })

    unclassified_category_count = sum(
        row['total'] for cat, row in category_counts.items() if cat not in known_categories
    )

    # Department aggregation from real UserProfile records
    department_rows = list(
        UserProfile.objects.exclude(department='').values('department').annotate(
            user_count=Count('pk', distinct=True),
            active_count=Count('pk', filter=Q(user__is_active=True), distinct=True),
            staff_count=Count(
                'pk',
                filter=Q(user__is_superuser=True)
                | Q(role__name__iexact='admin')
                | Q(role__name__iexact='technician')
                | Q(role__name__iexact='it support')
                | Q(role__name__iexact='support'),
                distinct=True,
            ),
        ).order_by('-user_count', 'department')
    )
    department_names = [row['department'] for row in department_rows]
    no_department_count = User.objects.filter(Q(profile__isnull=True) | Q(profile__department='')).count()

    locations_data = load_locations()
    campuses_map = {item['id']: item for item in locations_data.get('campuses', [])}
    buildings_map = {item['id']: item for item in locations_data.get('buildings', [])}
    room_rows = []
    for room in locations_data.get('rooms', []):
        building = buildings_map.get(room.get('building_id'), {})
        campus = campuses_map.get(building.get('campus_id'), {})
        room_rows.append({
            'campus_name': campus.get('name', ''),
            'building_name': building.get('name', ''),
            'code': room.get('code', ''),
            'name': room.get('name', ''),
        })

    return render(request, 'tickets/management.html', {
        'active_tab': tab,
        'query': query,
        'role_filter': role_filter,
        'active_filter': active_filter,
        'department_filter': department_filter,
        'has_user_filters': bool(query or role_filter or active_filter or department_filter),
        'filter_query': params.urlencode(),
        'user_totals': user_totals,
        'users_page_obj': users_page_obj,
        'roles': roles,
        'no_role_users_count': no_role_users_count,
        'category_rows': category_rows,
        'unclassified_category_count': unclassified_category_count,
        'total_tickets_count': Ticket.objects.count(),
        'department_rows': department_rows,
        'department_names': department_names,
        'no_department_count': no_department_count,
        'room_rows': room_rows,
        'campuses_count': len(locations_data.get('campuses', [])),
        'buildings_count': len(locations_data.get('buildings', [])),
    })
