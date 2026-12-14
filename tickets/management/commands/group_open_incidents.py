from collections import defaultdict

from django.core.management.base import BaseCommand
from django.db import transaction

from tickets.incident_keys import ACTIVE_STATUSES, incident_key
from tickets.incidents import lock_incident_group
from tickets.models import Ticket


class Command(BaseCommand):
    help = 'Xem trước/gom phiếu đang mở cùng nhóm sự cố và cùng vị trí; giữ nguyên các phiếu cũ trong lưu trữ.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Thực hiện gom; mặc định chỉ xem trước.')

    def handle(self, *args, **options):
        groups = defaultdict(list)
        for ticket in Ticket.objects.filter(status__in=ACTIVE_STATUSES).order_by('created_at', 'pk'):
            groups[incident_key(ticket.category, ticket.location)].append(ticket)
        duplicates = [tickets for tickets in groups.values() if len(tickets) > 1]
        for tickets in duplicates:
            codes = ', '.join(ticket.code for ticket in tickets)
            if options['apply']:
                with transaction.atomic():
                    group = lock_incident_group(tickets[0].category, tickets[0].location)
                self.stdout.write(f'{codes} → phiếu đại diện {group.representative.code}')
            else:
                self.stdout.write(f'{tickets[0].category_label} · {tickets[0].location}: {codes}')
        self.stdout.write(f'{len(duplicates)} nhóm trùng. ' + ('Đã gom, giữ nguyên phiếu cũ trong lưu trữ.' if options['apply'] else 'Chưa thay đổi dữ liệu. Thêm --apply để gom.'))
