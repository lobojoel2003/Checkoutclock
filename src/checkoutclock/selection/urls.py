from django.urls import path

from checkoutclock.selection import views

app_name = "selection"
urlpatterns = [
    path("review/", views.queue_view, name="queue"),
    path("review/<int:title_id>/decide/", views.decide, name="decide"),
    path("review/<int:title_id>/clear/", views.clear_decision, name="clear"),
    path("cart/", views.cart_view, name="cart"),
    path("cart/export.csv", views.cart_export, name="export"),
]
