# tickets/routing.py
from django.db.models import Count, Q

from .models import IncidentSubscription

URGENT_KEYWORDS = [
    "mất mạng toàn bộ", "sập mạng", "mất kết nối toàn", "toàn tòa nhà",
    "không có internet cả tầng", "server sập", "cáp quang đứt",
]
HIGH_KEYWORDS = [
    "mất mạng", "không vào được mạng", "rớt mạng liên tục",
    "không truy cập được", "wifi lỗi", "mất wifi",
    "máy chiếu hỏng", "không lên hình", "mất tiếng", "micro hỏng",
]
NORMAL_KEYWORDS = [
    "chậm", "lag", "ping cao", "chập chờn", "tải chậm",
     "máy chiếu mờ", "dây hdmi", "remote hết pin", "loa rè",
]


def detect_priority(title: str, description: str, reporter_count: int = 1) -> str:
    """
    Trả về một trong 4 giá trị của Ticket.PRIORITY_CHOICES:
    'low', 'normal', 'high', 'urgent'.
    """
    text = f"{title or ''} {description or ''}".lower()

    # Nhiều người cùng theo dõi 1 sự cố trùng -> tự nâng mức ưu tiên
    if reporter_count >= 5:
        return "urgent"
    if reporter_count >= 3:
        return "high"

    if any(kw in text for kw in URGENT_KEYWORDS):
        return "urgent"
    if any(kw in text for kw in HIGH_KEYWORDS):
        return "high"
    if any(kw in text for kw in NORMAL_KEYWORDS):
        return "normal"

    return "low"


def get_least_loaded_technician(technicians_qs):
    """
    Chọn kỹ thuật viên có ít ticket đang mở ('new', 'in_progress') nhất.
    """
    if not technicians_qs.exists():
        return None

    return (
        technicians_qs.annotate(
            open_ticket_count=Count(
                "assigned_tickets",
                filter=Q(assigned_tickets__status__in=["new", "in_progress"]),
                distinct=True,
            )
        )
        .order_by("open_ticket_count", "pk")
        .first()
    )


def auto_triage_ticket(ticket, technicians_qs, save: bool = True, preserve_priority: bool = False):
    """
    Tự động gán priority (nếu chưa chỉ định) và tự phân công kỹ thuật viên.
    """
    update_fields = []
    if not preserve_priority:
        reporter_count = IncidentSubscription.objects.filter(group__representative=ticket).count()
        new_priority = detect_priority(
            title=ticket.title,
            description=ticket.description,
            reporter_count=reporter_count,
        )
        if ticket.priority != new_priority:
            ticket.priority = new_priority
            update_fields.append("priority")

    assigned_tech = None
    if ticket.assigned_to_id is None:
        assigned_tech = get_least_loaded_technician(technicians_qs)
        if assigned_tech is not None:
            ticket.assigned_to = assigned_tech
            update_fields.append("assigned_to")

    if save and update_fields:
        ticket.save(update_fields=update_fields)

    return {
        "priority": ticket.priority,
        "assigned_to": assigned_tech or ticket.assigned_to,
    }
