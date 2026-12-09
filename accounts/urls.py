# accounts/urls.py
from django.contrib.auth.views import LogoutView
from django.urls import path

from .views import (
    HelpdeskLoginView,
    HelpdeskPasswordResetCompleteView,
    HelpdeskPasswordResetConfirmView,
    HelpdeskPasswordResetDoneView,
    HelpdeskPasswordResetView,
    register_view,
    verify_email_confirm_view,
    verify_email_resend_view,
    verify_email_sent_view,
)

app_name = 'accounts'

urlpatterns = [
    path('login/', HelpdeskLoginView.as_view(), name='login'),
    path('logout/', LogoutView.as_view(next_page='accounts:login'), name='logout'),
    path('register/', register_view, name='register'),
    path('verify-email/sent/', verify_email_sent_view, name='verify_email_sent'),
    path('verify-email/resend/', verify_email_resend_view, name='verify_email_resend'),
    path('verify-email/<uidb64>/<token>/', verify_email_confirm_view, name='verify_email_confirm'),
    path('password-reset/', HelpdeskPasswordResetView.as_view(), name='password_reset'),
    path('password-reset/done/', HelpdeskPasswordResetDoneView.as_view(), name='password_reset_done'),
    path('reset/<uidb64>/<token>/', HelpdeskPasswordResetConfirmView.as_view(), name='password_reset_confirm'),
    path('reset/done/', HelpdeskPasswordResetCompleteView.as_view(), name='password_reset_complete'),
]
