"""Context processor exposing real SQLite operational alerts to the top navbar."""

from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone

from .models import Order, Ticket


def nav_notifications(request):
    """Provide real open-ticket and delayed-shipment counts for topbar notifications."""
    cutoff_7_days = timezone.now() - timedelta(days=7)
    delayed_count = Order.objects.filter(
        status=Order.STATUS_SHIPPED,
    ).filter(
        Q(shipped_at__lt=cutoff_7_days) | Q(shipped_at__isnull=True, created_at__lt=cutoff_7_days)
    ).count()

    open_tickets_count = Ticket.objects.filter(status=Ticket.STATUS_OPEN).count()
    multi_ticket_customers = (
        Ticket.objects.filter(status=Ticket.STATUS_OPEN)
        .values('customer_phone')
        .annotate(open_cnt=Count('id'))
        .filter(open_cnt__gt=1)
        .count()
    )

    total_alerts = (1 if delayed_count else 0) + (1 if open_tickets_count else 0) + (1 if multi_ticket_customers else 0)

    return {
        'nav_alerts': {
            'delayed_count': delayed_count,
            'open_tickets_count': open_tickets_count,
            'multi_ticket_customers': multi_ticket_customers,
            'total_alerts': total_alerts,
        }
    }
