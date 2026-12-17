from django.urls import path

from checkoutclock.insights import views

app_name = "insights"
urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("forecast/", views.forecast_view, name="forecast"),
    path("licenses/", views.licenses_view, name="licenses"),
    path("value/", views.value_view, name="value"),
]
