"""
URL configuration for helpdesk_system project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import include, path
from django.views.i18n import JavaScriptCatalog

from django.contrib.auth.decorators import login_required
from django.views.generic import TemplateView

from .settings_views import set_language_view, settings_view

urlpatterns = [
    path("network-test/", login_required(TemplateView.as_view(template_name="network_test.html")), name="network_test"),
    path("settings/", settings_view, name="settings"),
    path("i18n/setlang/", set_language_view, name="set_language"),
    path("jsi18n/", JavaScriptCatalog.as_view(), name="javascript-catalog"),
    path("admin/", admin.site.urls),
    path("api/kb/", include("kb.api_urls")),
    path("kb/", include("kb.urls")),
    path("accounts/", include("accounts.urls")),
    path("", include("tickets.urls")),
]
