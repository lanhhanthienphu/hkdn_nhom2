from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import translation
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST


SEASON_COOKIE_NAME = "helpdesk_season"
THEME_COOKIE_NAME = "helpdesk_theme"
MOTION_COOKIE_NAME = "helpdesk_motion"

VALID_SEASONS = {"spring", "summer", "autumn", "winter", "classic", "usagi"}
VALID_THEMES = {"light", "dark", "system"}
VALID_MOTIONS = {"on", "off"}

DEFAULT_APPEARANCE = {
    "season": "summer",
    "theme": "light",
    "motion": "on",
}

PREFERENCE_COOKIE_AGE = 365 * 24 * 60 * 60


def _get_safe_redirect_target(request, fallback="settings"):
    next_url = (request.POST.get("next") or request.GET.get("next") or "").strip()
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return reverse(fallback)


def _read_pref(request, cookie_name, session_key, valid_values, default_value):
    cookie_val = request.COOKIES.get(cookie_name, "").strip().lower()
    if cookie_val in valid_values:
        return cookie_val
    session_val = str(request.session.get(session_key, "")).strip().lower()
    if session_val in valid_values:
        return session_val
    return default_value


def _write_appearance_cookies(response, request, season, theme, motion):
    request.session["helpdesk_season"] = season
    request.session["helpdesk_theme"] = theme
    request.session["helpdesk_motion"] = motion

    for cookie_name, value in (
        (SEASON_COOKIE_NAME, season),
        (THEME_COOKIE_NAME, theme),
        (MOTION_COOKIE_NAME, motion),
    ):
        response.set_cookie(
            cookie_name,
            value,
            max_age=PREFERENCE_COOKIE_AGE,
            samesite="Lax",
            path="/",
        )


@login_required
def settings_view(request):
    """Display and update user interface preferences (4-season theme, motion, language)."""
    supported_languages = dict(settings.LANGUAGES)
    current_language = translation.get_language() or settings.LANGUAGE_CODE
    if current_language not in supported_languages:
        current_language = current_language.split("-")[0]
    if current_language not in supported_languages:
        current_language = settings.LANGUAGE_CODE

    current_season = _read_pref(
        request, SEASON_COOKIE_NAME, "helpdesk_season", VALID_SEASONS, DEFAULT_APPEARANCE["season"]
    )
    current_theme = _read_pref(
        request, THEME_COOKIE_NAME, "helpdesk_theme", VALID_THEMES, DEFAULT_APPEARANCE["theme"]
    )
    current_motion = _read_pref(
        request, MOTION_COOKIE_NAME, "helpdesk_motion", VALID_MOTIONS, DEFAULT_APPEARANCE["motion"]
    )

    if request.method == "POST":
        action = request.POST.get("action", "").strip()
        response = redirect("settings")

        if action == "save_appearance":
            season = request.POST.get("season", current_season).strip().lower()
            theme_mode = request.POST.get("theme", current_theme).strip().lower()
            motion = request.POST.get("motion", current_motion).strip().lower()

            if season not in VALID_SEASONS:
                season = DEFAULT_APPEARANCE["season"]
            if theme_mode not in VALID_THEMES:
                theme_mode = DEFAULT_APPEARANCE["theme"]
            if motion not in VALID_MOTIONS:
                motion = DEFAULT_APPEARANCE["motion"]

            _write_appearance_cookies(response, request, season, theme_mode, motion)
            messages.success(request, _("Đã áp dụng giao diện mới cho toàn hệ thống."))
            return response

        if action == "reset_appearance":
            _write_appearance_cookies(
                response,
                request,
                DEFAULT_APPEARANCE["season"],
                DEFAULT_APPEARANCE["theme"],
                DEFAULT_APPEARANCE["motion"],
            )
            messages.success(request, _("Đã khôi phục giao diện mặc định."))
            return response

        if action == "set_theme":
            theme_mode = request.POST.get("theme", "").strip().lower()
            if theme_mode in VALID_THEMES:
                _write_appearance_cookies(response, request, current_season, theme_mode, current_motion)
                messages.success(request, _("Đã cập nhật giao diện hiển thị."))
            return response

        if action == "set_language":
            lang_code = request.POST.get("language", "").strip()
            if lang_code in supported_languages:
                translation.activate(lang_code)
                request.session["django_language"] = lang_code
                response.set_cookie(
                    settings.LANGUAGE_COOKIE_NAME,
                    lang_code,
                    max_age=PREFERENCE_COOKIE_AGE,
                    samesite="Lax",
                    path="/",
                )
                messages.success(request, _("Đã cập nhật ngôn ngữ hiển thị."))
            return response

    context = {
        "current_language": current_language,
        "current_season": current_season,
        "current_theme": current_theme,
        "current_motion": current_motion,
        "languages": settings.LANGUAGES,
    }
    return render(request, "settings.html", context)


@require_POST
def set_language_view(request):
    """Switch active UI language and persist in both Django Session and Cookie."""
    supported_languages = dict(settings.LANGUAGES)
    lang_code = request.POST.get("language", "").strip()
    target_url = _get_safe_redirect_target(request)
    response = redirect(target_url)

    if lang_code in supported_languages:
        translation.activate(lang_code)
        request.session["django_language"] = lang_code
        response.set_cookie(
            settings.LANGUAGE_COOKIE_NAME,
            lang_code,
            max_age=PREFERENCE_COOKIE_AGE,
            samesite="Lax",
            path="/",
        )
        if request.user.is_authenticated:
            messages.success(request, _("Đã cập nhật ngôn ngữ hiển thị."))

    return response
