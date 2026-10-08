from django.urls import path

from . import views


app_name = "station"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("inbound/", views.inbound, name="inbound"),
    path("pickup/", views.pickup, name="pickup"),
    path("stale/", views.stale, name="stale"),
    path("issues/", views.issues, name="issues"),
    path("shipments/", views.shipments, name="shipments"),
    path("stats/", views.stats, name="stats"),
    path("sql-objects/", views.sql_objects, name="sql_objects"),
]
