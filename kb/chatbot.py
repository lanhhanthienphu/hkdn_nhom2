"""Helpdesk answers backed by published guides and an optional Deploy DeepSeek model."""

import json
import logging
from urllib.error import HTTPError
import os
import re
import unicodedata
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.urls import reverse
from django.utils.html import strip_tags
from django.utils.text import Truncator

from .models import Article

logger = logging.getLogger(__name__)


MAX_MESSAGE_LENGTH = 1200
MAX_ANSWER_LENGTH = 2400

SEARCH_STOP_WORDS = frozenset(
    "ban cach can cac cho chua cua dang duoc giup hay hoi huong dan ket khi "
    "khong lam loi mang may minh mot muon nao nay noi nhung qua roi sao the "
    "thi thiet tinh toi tren van voi xem".split()
)

NETWORK_TOPICS = (
    (
        "vpn",
        ("vpn",),
        "Kiểm tra kết nối VPN\n\n"
        "1. Mở một trang web để kiểm tra Internet trước.\n"
        "2. Kiểm tra ngày giờ trên thiết bị và chọn cấu hình VPN do đơn vị cấp.\n"
        "3. Thử kết nối lại. Ghi mã lỗi nếu VPN vẫn báo lỗi.",
    ),
    (
        "printer",
        ("printer",),
        "Kiểm tra máy in mạng\n\n"
        "1. Xem máy in đã bật, có giấy và có báo kẹt giấy không.\n"
        "2. Chọn đúng máy in trong hộp thoại In.\n"
        "3. In thử một trang. Ghi tên máy in và vị trí nếu thiết bị vẫn ngoại tuyến.",
    ),
    (
        "network",
        ("cap mang", "day mang", "mang day", "lan", "ethernet"),
        "Kiểm tra mạng dây\n\n"
        "1. Cắm lại cáp ở máy tính và ổ mạng.\n"
        "2. Kiểm tra đèn trên cổng mạng nếu cổng có đèn báo.\n"
        "3. Thử một sợi cáp đang hoạt động nếu có. Ghi vị trí ổ mạng nếu sự cố còn tiếp diễn.",
    ),
    (
        "network",
        ("mang cham", "wifi cham", "mang chap chon", "wifi chap chon", "internet cham"),
        "Kiểm tra mạng chậm\n\n"
        "1. Mở vài trang web để xem lỗi xảy ra ở một trang hay nhiều trang.\n"
        "2. Tạm dừng tải tệp hoặc xem video và thử lại.\n"
        "3. Đến gần điểm phát Wi-Fi hơn hoặc hỏi xem thiết bị khác có bị chậm cùng lúc không.",
    ),
    (
        "network",
        (
            "mat wifi", "loi wifi", "mat mang", "khong co internet", "khong vao duoc wifi",
            "khong ket noi duoc wifi", "wifi khong ket noi", "wifi mat ket noi",
            "wifi khong vao duoc", "wifi khong co internet",
        ),
        "Kiểm tra kết nối Wi-Fi\n\n"
        "1. Tắt chế độ máy bay, bật Wi-Fi và chọn đúng tên mạng.\n"
        "2. Ngắt kết nối rồi kết nối lại.\n"
        "3. Mở một trang web khác hoặc hỏi xem thiết bị bên cạnh có kết nối được không.",
    ),
)


def _normalize(value):
    value = unicodedata.normalize("NFD", value.lower().replace("đ", "d"))
    value = "".join(char for char in value if unicodedata.category(char) != "Mn")
    value = re.sub(r"[^a-z0-9]+", " ", value).strip()
    value = re.sub(r"\bwi fi\b", "wifi", value)
    return re.sub(r"\bmay in\b", "printer", value)


def _mentions(text, phrases):
    padded = f" {text} "
    return any(f" {phrase} " in padded for phrase in phrases)


def _published_articles(text, limit=3):
    terms = {term for term in text.split() if len(term) > 2 or term == "ip"}
    terms.difference_update(SEARCH_STOP_WORDS)
    if not terms:
        return []

    scored = []
    queryset = Article.objects.filter(is_published=True).only("title", "content", "keywords")
    for article in queryset.iterator():
        title = _normalize(article.title)
        content = _normalize(article.content)
        keywords = _normalize(article.keywords or "")

        title_matches = terms.intersection(title.split())
        content_matches = terms.intersection(content.split())
        keyword_matches = terms.intersection(keywords.split())

        score = (
            5 * len(title_matches)
            + len(content_matches)
            + 7 * len(keyword_matches)
        )
        if score > 0:
            if _mentions(title, (text,)) or (keywords and _mentions(keywords, (text,))):
                score += 4
            scored.append((score, article))
    scored.sort(key=lambda item: (-item[0], -item[1].pk))
    return [article for _, article in scored[:limit]]


def _recent_history(history):
    if not isinstance(history, list):
        return []

    turns = []
    for item in history[-6:]:
        if not isinstance(item, dict) or item.get("role") not in ("user", "assistant"):
            continue
        content = item.get("content")
        if isinstance(content, str) and content.strip():
            turns.append({"role": item["role"], "content": content.strip()[:MAX_MESSAGE_LENGTH]})
    return turns


def _network_topic(text):
    if text == "wifi":
        text = "loi wifi"
    for category, phrases, answer in NETWORK_TOPICS:
        if _mentions(text, phrases):
            return category, answer
    return None, None


def _ticket_link(category=None):
    url = reverse("tickets:create")
    if category:
        url += "?" + urlencode({"category": category})
    return {"label": "Tạo ticket hỗ trợ", "url": url}


def _result(answer, *, articles=(), action=None, follow_up=""):
    return {
        "answer": answer,
        "sources": [article.title for article in articles],
        "articles": [
            {"title": article.title, "url": reverse("kb:article_detail", args=[article.pk])}
            for article in articles
        ],
        "actions": [action] if action else [],
        "follow_up": follow_up,
    }


DEFAULT_AI_BASE_URL = "https://api-cdn.deploy.com/api/v1"
DEFAULT_AI_MODEL = "deepseek-ai/deepseek-v4.1-flash-1214"
VALID_REASONING_EFFORTS = frozenset({"none", "low", "high", "max"})


def _resolve_chat_endpoint(base_url):
    url = (base_url or "").strip().rstrip("/") or DEFAULT_AI_BASE_URL
    if not url.startswith("https://"):
        return None
    if url.endswith("/chat/completions"):
        return url
    return f"{url}/chat/completions"


def _resolve_reasoning_effort(raw_value):
    value = (raw_value or "").strip().lower()
    if not value:
        return "none"
    if value in VALID_REASONING_EFFORTS:
        return value
    if value.isdigit():
        level = int(value)
        if 1 <= level <= 100:
            return level
    logger.warning("Deploy AI: invalid DEPLOY_REASONING_EFFORT, falling back to 'none'")
    return "none"


def _cloud_answer(question, history, articles):
    key = os.environ.get("DEPLOY_API_KEY", "").strip()
    if not key:
        return None

    endpoint = _resolve_chat_endpoint(os.environ.get("DEPLOY_AI_BASE_URL", ""))
    if not endpoint:
        logger.warning("Deploy AI: invalid DEPLOY_AI_BASE_URL (must start with https://)")
        return None

    model = os.environ.get("DEPLOY_AI_MODEL", "").strip() or DEFAULT_AI_MODEL
    if not re.fullmatch(r"[a-zA-Z0-9_.-]+(/[a-zA-Z0-9_.-]+)?", model):
        logger.warning("Deploy AI: invalid DEPLOY_AI_MODEL")
        return None

    reasoning_effort = _resolve_reasoning_effort(os.environ.get("DEPLOY_REASONING_EFFORT", ""))
    context = "\n\n".join(
        f"Bài hướng dẫn: {article.title}\n{Truncator(article.content).chars(1500)}"
        for article in articles
    )
    messages = [
        {
            "role": "system",
            "content": (
                "Bạn là trợ lý tiếng Việt của Helpdesk. Trả lời ngắn bằng văn bản thuần, "
                "dùng danh sách đánh số khi hướng dẫn. Dựa vào bài hướng dẫn và cách kiểm tra "
                "mạng cơ bản. Khi có số đo, nêu chỉ số bất thường, tác động và cách kiểm tra lại. "
                "Đừng khẳng định nguyên nhân khi thiếu bằng chứng. Nếu thiếu dữ kiện, hỏi thêm hoặc "
                "đề nghị tạo ticket. Giữ riêng mật khẩu và OTP. Chuyển các thao tác quản trị "
                "router/switch cho kỹ thuật viên.\n\n"
                f"Kho kiến thức:\n{context}"
            ),
        },
        *history,
        {"role": "user", "content": question},
    ]

    payload = json.dumps({
        "model": model,
        "messages": messages,
        "max_completion_tokens": 600,
        "reasoning_effort": reasoning_effort,
    }).encode()
    try:
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
            "User-Agent": "Helpdesk-UTH/1.0",
        }
        request = Request(endpoint, data=payload, headers=headers)
        with urlopen(request, timeout=20) as response:
            data = json.loads(response.read(65536))
    except HTTPError as exc:
        code = None
        try:
            with exc:
                err_body = json.loads(exc.read(65536))
            error_obj = err_body.get("error") if isinstance(err_body, dict) else None
            if isinstance(error_obj, dict):
                code = error_obj.get("code") or error_obj.get("type")
        except (OSError, ValueError, AttributeError, TypeError):
            pass
        safe_code = code if isinstance(code, (int, str)) and re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", str(code)) else "unknown"
        logger.warning("Deploy AI HTTP %s, code %s, model %s", exc.code, safe_code, model)
        if exc.code in (404, 410):
            logger.warning("Choose an active DEPLOY_AI_MODEL and restart Django.")
        return None
    except (OSError, ValueError) as exc:
        logger.warning("Deploy AI request failed (%s)", type(exc).__name__)
        return None

    if not isinstance(data, dict) or data.get("error"):
        logger.warning("Deploy AI returned an unsuccessful response")
        return None
    choices = data.get("choices")
    answer = None
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        message = choices[0].get("message")
        if isinstance(message, dict):
            answer = message.get("content")
    if not isinstance(answer, str) or not answer.strip():
        logger.warning("Deploy AI returned no text for %s", model)
        return None
    return Truncator(answer.strip()).chars(MAX_ANSWER_LENGTH)


def answer_question(question, history=None):
    question = question.strip()[:MAX_MESSAGE_LENGTH]
    text = _normalize(question)
    turns = _recent_history(history)
    category, prepared_answer = _network_topic(text)

    if text in {"xin chao", "chao ban", "chao", "hello", "hi", "alo"}:
        return _result("Chào bạn! Bạn đang gặp lỗi về Wi-Fi, mạng dây, VPN hay máy in?")

    if _mentions(text, ("van chua duoc", "van khong duoc", "chua khac phuc", "van loi", "da thu roi")):
        for turn in reversed(turns):
            if category:
                break
            if turn["role"] == "user":
                category, _ = _network_topic(_normalize(turn["content"]))
        return _result(
            "Bạn hãy gửi ticket để kỹ thuật viên kiểm tra. Ghi vị trí, thời điểm xảy ra, "
            "thông báo lỗi và các bước bạn đã thử. Bạn có thể đính kèm ảnh lỗi.",
            action=_ticket_link(category),
        )

    if _mentions(text, ("tao ticket", "gui ticket", "tao phieu", "bao su co", "gui yeu cau")):
        return _result(
            "Điền tiêu đề, nhóm sự cố, vị trí và các bước đã thử. Thêm ảnh thông báo lỗi nếu có.",
            action=_ticket_link(category),
        )

    if _mentions(text, ("theo doi ticket", "xem ticket", "trang thai ticket", "ticket cua toi")):
        return _result(
            "Mở danh sách ticket và chọn yêu cầu để xem trạng thái, lịch sử xử lý hoặc gửi phản hồi.",
            action={"label": "Mở danh sách ticket", "url": reverse("tickets:list")},
        )

    if _mentions(text, ("cong dung", "chuc nang", "web nay", "trang web", "du an nay")) or text == "helpdesk":
        return _result(
            "Helpdesk tiếp nhận và theo dõi yêu cầu hỗ trợ sự cố mạng. "
            "Bạn có thể tra cứu bài hướng dẫn, gửi ticket và trao đổi với kỹ thuật viên.",
            action={"label": "Mở kho kiến thức", "url": reverse("kb:article_list")},
        )

    articles = _published_articles(text)
    cloud_answer = _cloud_answer(question, turns, articles)

    if cloud_answer:
        result = _result(cloud_answer, articles=articles, follow_up="Vẫn chưa được")
        result["cloud"] = True
        return result

    if articles:
        article = articles[0]
        excerpt = Truncator(strip_tags(article.content).strip()).chars(600)
        return _result(
            f"{article.title}\n\n{excerpt}",
            articles=articles,
            follow_up="Vẫn chưa được",
        )

    if prepared_answer:
        result = _result(prepared_answer, articles=articles, follow_up="Vẫn chưa được")
        result["cloud"] = False
        return result

    return _result(
        "Bạn đang dùng Wi-Fi, mạng dây, VPN hay máy in? Cho mình biết vị trí và lỗi đang hiện. "
        "Bạn cũng có thể gửi ticket nếu cần kỹ thuật viên hỗ trợ.",
        action=_ticket_link(),
    )
