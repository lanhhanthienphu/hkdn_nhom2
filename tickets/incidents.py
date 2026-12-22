"""Serialize reports for one active incident without sharing private ticket data."""

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Case, IntegerField, Value, When
from django.utils.translation import gettext as _

from notifications.ticket_events import notify_incident_progress

from .incident_keys import ACTIVE_STATUSES, incident_key, normalized_location
from .models import IncidentGroup, IncidentSubscription, Ticket


def matching_tickets(category, location):
    expected = normalized_location(location)
    candidates = Ticket.objects.filter(category=category, status__in=ACTIVE_STATUSES).annotate(
        working_first=Case(When(status='in_progress', then=Value(0)), default=Value(1), output_field=IntegerField()),
    ).order_by('working_first', 'created_at', 'pk')
    return [ticket for ticket in candidates if normalized_location(ticket.location) == expected]


def find_active_incident(category, location):
    group = IncidentGroup.objects.select_related('representative').filter(
        active_key=incident_key(category, location), representative__status__in=ACTIVE_STATUSES,
    ).first()
    if group:
        return group.representative
    return next(iter(matching_tickets(category, location)), None)


def lock_incident_group(category, location):
    """Must run inside the creation transaction, before writing any upload.

    The unique active key arbitrates simultaneous requests across workers.
    Row locks serialize subscription/creation on databases supporting them;
    SQLite may reject a busy writer, which the view safely asks to retry.
    """
    key = incident_key(category, location)
    while True:
        group, _ = IncidentGroup.objects.get_or_create(active_key=key)
        group = IncidentGroup.objects.select_for_update().get(pk=group.pk)
        if group.representative_id:
            representative = Ticket.objects.get(pk=group.representative_id)
            if representative.status in ACTIVE_STATUSES:
                _merge_existing(group, matching_tickets(category, location))
                return group
            group.active_key = None
            group.save(update_fields=['active_key'])
            continue

        existing = matching_tickets(category, location)
        if existing:
            representative = existing[0]
            group.representative = representative
            group.save(update_fields=['representative'])
            _merge_existing(group, existing)
        return group


def _merge_existing(group, tickets):
    for ticket in tickets:
        IncidentSubscription.objects.get_or_create(group=group, user_id=ticket.created_by_id)
    # Keep old rows/files/conversations as an archive. Operational queries show
    # only the representative; no existing report is physically deleted.
    Ticket.all_objects.filter(pk__in=[ticket.pk for ticket in tickets if ticket.pk != group.representative_id]).update(
        duplicate_of_id=group.representative_id,
    )


def subscribe(group, user):
    subscription, created = IncidentSubscription.objects.get_or_create(group=group, user=user)
    if created and user.pk != group.representative.created_by_id:
        notify_incident_progress(group.representative, user)
    return subscription


def follow_existing_incident(*, user, category, location):
    if not user.is_authenticated or not user.is_active:
        raise PermissionDenied
    with transaction.atomic(durable=True):
        group = lock_incident_group(category, location)
        if not group.representative_id:
            # Do not leave an empty slot when the incident finished between the
            # browser's advisory lookup and this POST.
            group.delete()
            return None
        subscribe(group, user)
        return group.representative


def incident_message(ticket):
    state = _('đang được xử lý') if ticket.status == 'in_progress' else _('đã được ghi nhận và đang chờ xử lý')
    return _('Sự cố %(category)s ở %(location)s %(state)s.') % {
        'category': ticket.category_label,
        'location': ticket.location,
        'state': state,
    }
