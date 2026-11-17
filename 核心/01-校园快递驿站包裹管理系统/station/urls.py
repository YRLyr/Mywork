from django.urls import path

from . import auth, issue_ai, views, rag_views


app_name = "station"

urlpatterns = [
    path("assistant/", rag_views.assistant, name="assistant"),
    path("api/assistant/answer/", rag_views.answer_api, name="assistant_answer"),
    path("login/", auth.login_view, name="login"),
    path("logout/", auth.logout_view, name="logout"),
    path("", views.dashboard, name="dashboard"),
    path("api/dashboard/overview/", views.dashboard_overview_api, name="dashboard_overview_api"),
    path("inbound/", views.inbound, name="inbound"),
    path("pickup/", views.pickup, name="pickup"),
    path("stale/", views.stale, name="stale"),
    path("issues/", views.issues, name="issues"),
    path("api/issues/ai/", issue_ai.create, name="issue_ai_create"),
    path("api/issues/ai/<uuid:task_id>/", issue_ai.status),
    path("api/issues/ai/<uuid:task_id>/execute/", issue_ai.execute),
    path("api/issues/ai/<uuid:task_id>/cancel/", issue_ai.cancel),
    path("shipments/", views.shipments, name="shipments"),
    path("stats/", views.stats, name="stats"),
    path("sql-objects/", views.sql_objects, name="sql_objects"),
]
