from django.urls import path

from . import account_management_views, chat_views, views

app_name = 'tickets'

urlpatterns = [
    path('', views.home, name='home'),
    path('dashboard/', views.dashboard_dispatcher, name='dashboard'),
    path('dashboard/admin/', views.admin_dashboard, name='admin_dashboard'),
    path('dashboard/technician/', views.technician_dashboard, name='technician_dashboard'),
    path('dashboard/reports/', views.reports_view, name='reports'),
    path('dashboard/reports/export.csv', views.reports_export_csv, name='reports_export_csv'),
    path('dashboard/management/', views.management_view, name='management'),
    path('dashboard/management/users/add/', account_management_views.user_add_view, name='user_add'),
    path('dashboard/management/users/<int:user_id>/edit/', account_management_views.user_edit_view, name='user_edit'),
    path('dashboard/management/users/<int:user_id>/toggle-active/', account_management_views.user_toggle_active_view, name='user_toggle_active'),
    path('dashboard/management/users/<int:user_id>/password/', account_management_views.user_reset_password_view, name='user_reset_password'),
    path('dashboard/management/users/<int:user_id>/delete/', account_management_views.user_delete_view, name='user_delete'),
    path('tickets/', views.ticket_list, name='list'),
    path('tickets/new/', views.ticket_create, name='create'),
    path('tickets/incidents/check/', views.incident_check, name='incident_check'),
    path('tickets/incidents/follow/', views.incident_follow, name='incident_follow'),
    path('tickets/<int:ticket_id>/progress/', views.incident_progress, name='progress'),
    path('tickets/<int:ticket_id>/', views.ticket_detail, name='detail'),
    path('tickets/<int:ticket_id>/chat/messages/', chat_views.ticket_chat_messages, name='chat_messages'),
    path('tickets/<int:ticket_id>/chat/read/', chat_views.ticket_chat_mark_read, name='chat_mark_read'),
    path('tickets/<int:ticket_id>/edit/', views.ticket_edit, name='edit'),
    path('tickets/<int:ticket_id>/delete/', views.ticket_delete, name='delete'),
    path('tickets/<int:ticket_id>/attachments/<int:attachment_id>/download/',
         views.attachment_download, name='attachment_download'),
    path('tickets/<int:ticket_id>/assign/', views.ticket_assign, name='assign'),
    path('tickets/<int:ticket_id>/unassign/', views.ticket_unassign, name='unassign'),
    path('tickets/<int:ticket_id>/status/', views.ticket_change_status, name='change_status'),
    path('tickets/<int:ticket_id>/priority/', views.ticket_change_priority, name='change_priority'),
]
