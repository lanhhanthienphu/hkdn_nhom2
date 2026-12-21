import json
import logging
import os
from urllib.request import Request, urlopen

from django.db.models import Case, Count, IntegerField, Value, When

logger = logging.getLogger(__name__)

# Thứ tự sắp xếp (số nhỏ đứng trước)
PRIORITY_RANK = {
    "urgent": 1,
    "high": 2,
    "normal": 3,
    "low": 4,
}

URGENT_KEYWORDS = (
    "mất mạng toàn", "mat mang toan", "sập", "sap", "phòng thi", "phong thi",
    "thi online", "đang dạy", "dang day", "khẩn cấp", "khan cap", "chập điện",
)
HIGH_KEYWORDS = (
    "không vào được", "khong vao duoc", "mất wifi", "mat wifi", "vpn",
    "đăng ký học phần", "dang ky hoc phan", "máy chiếu", "may chieu",
    "502", "bị khóa", "bi khoa", "locked",
)


def _rule_based_priority(title: str, description: str, category: str = "") -> str:
    text = f"{title} {description}".lower()
    if any(kw in text for kw in URGENT_KEYWORDS):
        return "urgent"
    if any(kw in text for kw in HIGH_KEYWORDS) or category in ("network", "vpn"):
        return "high"
    if category == "printer":
        return "normal"
    return "low"


def _ai_priority(title: str, description: str, category: str = ""):
    """Gọi Gemini API phân loại priority; lỗi/timeout trả về None."""
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return None

    model = os.getenv("GEMINI_MODEL", "").strip() or "gemini-2.5-flash"
    endpoint = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={key}"
    )

    prompt = (
        "Bạn là bộ phân luồng sự cố IT Helpdesk trường đại học UTH.\n"
        "Hãy phân loại mức độ ưu tiên cho ticket sau CHỈ BẰNG ĐÚNG 1 TỪ: "
        "urgent, high, normal hoặc low.\n"
        "- urgent: Mất mạng diện rộng, sập server, đang thi/đang dạy hỏng thiết bị.\n"
        "- high: Mất Wi-Fi/VPN, lỗi đăng ký học phần, khóa tài khoản, không vào được web trường.\n"
        "- normal: Lỗi máy in, phần mềm cài đặt, lỗi kỹ thuật thông thường.\n"
        "- low: Hỏi hướng dẫn sử dụng, yêu cầu không gấp.\n\n"
        f"Danh mục: {category}\n"
        f"Tiêu đề: {title}\n"
        f"Mô tả: {description}\n"
        "Trả lời duy nhất 1 từ: urgent, high, normal hoặc low."
    )

    payload = json.dumps({
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"maxOutputTokens": 5, "temperature": 0.0},
    }).encode("utf-8")

    try:
        request = Request(endpoint, data=payload, headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=5) as response:
            data = json.loads(response.read(8192))
        text = data["candidates"][0]["content"]["parts"][0]["text"].strip().lower()
        for code in ("urgent", "high", "normal", "low"):
            if code in text:
                return code
    except Exception as exc:
        logger.warning("AI triage failed (%s), fallback to rules", type(exc).__name__)
    return None


def classify_ticket_priority(title: str, description: str, category: str = "") -> str:
    """Trả về một trong: 'urgent', 'high', 'normal', 'low'."""
    return _ai_priority(title, description, category) or _rule_based_priority(
        title, description, category
    )


def apply_triage_ordering(queryset):
    """
    Sắp xếp hàng đợi Ticket theo đúng 3 tầng:
    1. Số lượng người cùng báo sự cố (giảm dần)
    2. Độ ưu tiên từ AI / quy tắc: urgent -> high -> normal -> low
    3. First In, First Out: created_at tăng dần (ai gửi trước xử lý trước)
    """
    return queryset.annotate(
        report_count=Case(
            When(incident_group__isnull=False, then=Count("incident_group__subscriptions", distinct=True)),
            default=Value(1),
            output_field=IntegerField(),
        ),
        priority_rank=Case(
            When(priority="urgent", then=Value(1)),
            When(priority="high", then=Value(2)),
            When(priority="normal", then=Value(3)),
            default=Value(4),
            output_field=IntegerField(),
        ),
    ).order_by("-report_count", "priority_rank", "created_at")
