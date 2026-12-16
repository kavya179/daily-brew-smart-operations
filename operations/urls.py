"""URL routes for Part C – Customer Support & Order Management Tool."""

from django.urls import path

from . import views

app_name = 'operations'

urlpatterns = [
    path('', views.dashboard_view, name='dashboard'),
    path('orders/', views.orders_view, name='orders'),
    path('products/', views.products_view, name='products'),
    path('tickets/', views.tickets_view, name='tickets'),
    path('settings/', views.settings_view, name='settings'),
    path(
        'tickets/<str:ticket_id>/toggle/',
        views.toggle_ticket_status_view,
        name='toggle_ticket_status',
    ),
]
