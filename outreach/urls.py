from django.urls import path

from . import views

urlpatterns = [
    path('', views.dashboard, name='outreach'),
    path('api/candidate/<int:pk>/', views.candidate_state, name='outreach_candidate'),
    path('api/candidate/<int:pk>/<slug:action>/', views.candidate_action, name='outreach_candidate_action'),
    path('api/bulk/', views.bulk, name='outreach_bulk'),
    path('api/add-post/', views.add_post, name='outreach_add_post'),
    path('api/scan-now/', views.scan_now, name='outreach_scan_now'),
    path('api/run-status/', views.run_status, name='outreach_run_status'),
    path('searches/save/', views.save_query, name='outreach_save_query'),
    path('searches/<int:pk>/delete/', views.delete_query, name='outreach_delete_query'),
    path('searches/starter/', views.starter_queries, name='outreach_starter_queries'),
    path('settings/save/', views.save_settings, name='outreach_save_settings'),
]
