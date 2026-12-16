"""Django admin registration for Order and Ticket models."""

from django.contrib import admin

from .models import Order, Ticket


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        'order_id',
        'customer_name',
        'customer_phone',
        'status',
        'courier_name',
        'awb_number',
        'total_amount',
        'created_at',
    )
    list_filter = ('status', 'courier_name')
    search_fields = ('order_id', 'customer_phone', 'awb_number', 'customer_name')


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = (
        'ticket_id',
        'customer_name',
        'customer_phone',
        'subject',
        'status',
        'priority',
        'created_at',
    )
    list_filter = ('status', 'priority')
    search_fields = ('ticket_id', 'customer_phone', 'customer_name', 'subject')
