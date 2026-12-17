from django.urls import path

from checkoutclock.catalog import views

app_name = "catalog"
urlpatterns = [
    path("titles/<int:pk>/", views.title_detail, name="title"),
    path("imports/", views.import_list, name="imports"),
    path("imports/<int:pk>/", views.import_detail, name="import_detail"),
    path("imports/template.csv", views.template_csv, name="template"),
]
