"""
Reusable deterministic business logic for Part C – Customer Support & Order Management.
- Order search by customer phone, Order ID, or AWB number (indexed lookups, newest first)
- Deterministic suggested reply generator (no external AI API calls)
- Bulk ticket enrichment (latest order + delayed >7d + multiple open tickets flags)
"""

import re
from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone

from .models import Order, Ticket


def normalize_phone_candidates(raw_query: str) -> list[str]:
    """
    Build normalized phone variants (e.g., 10-digit, +91-prefixed) so indexed
    exact/`IN` lookups match whether staff types '9876543210' or '+91 98765-43210'.
    """
    cleaned = (raw_query or '').strip()
    digits = re.sub(r'\D', '', cleaned)
    candidates = []
    if cleaned:
        candidates.append(cleaned)
    if digits:
        candidates.append(digits)
        if len(digits) == 10:
            candidates.append(f'+91{digits}')
            candidates.append(f'91{digits}')
        elif len(digits) == 12 and digits.startswith('91'):
            ten_digit = digits[2:]
            candidates.append(ten_digit)
            candidates.append(f'+91{ten_digit}')
        elif len(digits) == 11 and digits.startswith('0'):
            ten_digit = digits[1:]
            candidates.append(ten_digit)
            candidates.append(f'+91{ten_digit}')
    # Preserve order while deduplicating
    return list(dict.fromkeys(candidates))


def search_orders(query: str = '', status_filter: str = ''):
    """
    Search orders by customer phone number, Order ID, or AWB/tracking number.
    Always returns matching orders ordered newest first (-created_at, -id).
    """
    queryset = Order.objects.all()
    q = (query or '').strip()
    status_clean = (status_filter or '').strip()

    if status_clean in dict(Order.STATUS_CHOICES):
        queryset = queryset.filter(status=status_clean)

    if q:
        phone_candidates = normalize_phone_candidates(q)
        # Prefer exact/prefix indexed lookups rather than leading-wildcard LIKE
        lookup = (
            Q(order_id__iexact=q)
            | Q(order_id__istartswith=q)
            | Q(awb_number__iexact=q)
            | Q(awb_number__istartswith=q)
            | Q(customer_phone__in=phone_candidates)
        )
        queryset = queryset.filter(lookup)

    return queryset.order_by('-created_at', '-id')


def build_suggested_reply(
    ticket: Ticket,
    latest_order: Order | None,
    is_delayed: bool = False,
    multiple_open_tickets: bool = False,
) -> str:
    """
    Generate a deterministic, ready-to-edit support reply based on the customer's
    latest order status. Uses pure Python templates (zero LLM/API calls).
    """
    name = ticket.customer_name or 'Customer'

    if latest_order is None:
        return (
            f"Hi {name},\n\n"
            f"Thank you for reaching out to Daily Brew Support regarding your ticket ({ticket.ticket_id}). "
            f"We could not locate an order linked to your phone number ({ticket.customer_phone}).\n\n"
            "Could you please share your Order ID (e.g., DB-10001), the registered email address, "
            "or your payment reference number so we can check your order right away?\n\n"
            "Warm regards,\nDaily Brew Customer Support"
        )

    order_id = latest_order.order_id
    status = latest_order.status
    courier = latest_order.courier_name or 'our courier partner'
    awb = latest_order.awb_number or 'pending AWB'

    follow_up_note = (
        "\nWe also noticed you have another open inquiry with us—we are reviewing everything together "
        "to ensure a complete resolution."
        if multiple_open_tickets
        else ''
    )

    if status == Order.STATUS_PACKED:
        return (
            f"Hi {name},\n\n"
            f"Thank you for contacting Daily Brew Support. Your order {order_id} is currently Packed "
            f"and is being prepared at our roastery for dispatch (orders normally ship within 1–2 business days).\n\n"
            "As soon as our courier partner picks it up, we will share your AWB tracking link via SMS and email."
            f"{follow_up_note}\n\n"
            "Warm regards,\nDaily Brew Customer Support"
        )

    if status == Order.STATUS_SHIPPED:
        delay_note = (
            "\n\nWe sincerely apologize that your shipment has been in transit for over 7 days. "
            "We have flagged this with our logistics team for a priority follow-up with the courier."
            if is_delayed
            else "\n\nStandard delivery typically takes 3–7 business days depending on your pincode."
        )
        return (
            f"Hi {name},\n\n"
            f"Good news—your Daily Brew order {order_id} has been Shipped via {courier} "
            f"with tracking/AWB number {awb}.{delay_note}"
            f"{follow_up_note}\n\n"
            "Please let us know if you need any further assistance.\n\n"
            "Warm regards,\nDaily Brew Customer Support"
        )

    if status == Order.STATUS_DELIVERED:
        return (
            f"Hi {name},\n\n"
            f"Our records show that your order {order_id} (AWB: {awb} via {courier}) was marked as Delivered.\n\n"
            "Could you please check with your household members, building security, or reception desk "
            "to confirm if someone collected the parcel on your behalf? If you still haven't received it "
            "or if anything arrived damaged, please reply here within 48 hours so we can help immediately."
            f"{follow_up_note}\n\n"
            "Warm regards,\nDaily Brew Customer Support"
        )

    if status == Order.STATUS_RETURNED:
        return (
            f"Hi {name},\n\n"
            f"We checked your order {order_id} (AWB: {awb}) and see that the shipment was marked as Returned "
            "to our warehouse (for example, due to an unsuccessful delivery attempt or address issue).\n\n"
            "Please let us know whether you would prefer a free re-shipment to your confirmed address "
            "or a full refund to your original payment method, and our team will process it promptly."
            f"{follow_up_note}\n\n"
            "Warm regards,\nDaily Brew Customer Support"
        )

    return (
        f"Hi {name},\n\n"
        f"Thank you for contacting Daily Brew Support about order {order_id} (current status: {status}). "
        "Our team is reviewing your request and will update you shortly.\n\n"
        "Warm regards,\nDaily Brew Customer Support"
    )


def enrich_tickets_with_context(tickets) -> list[dict]:
    """
    Attach latest_order, suggested_reply, and operational flags to each Ticket
    using bulk queries (avoids per-ticket N+1 SQL queries).
    """
    ticket_list = list(tickets)
    if not ticket_list:
        return []

    phones = list({t.customer_phone for t in ticket_list if t.customer_phone})

    # 1. Fetch open-ticket counts per customer phone in a single GROUP BY query
    open_counts_qs = (
        Ticket.objects.filter(customer_phone__in=phones, status=Ticket.STATUS_OPEN)
        .values('customer_phone')
        .annotate(total=Count('id'))
    )
    open_count_map = {row['customer_phone']: row['total'] for row in open_counts_qs}

    # 2. Fetch orders for these customers sorted newest first; pick first per phone
    latest_order_map = {}
    orders_qs = Order.objects.filter(customer_phone__in=phones).order_by('-created_at', '-id')
    for order in orders_qs:
        if order.customer_phone not in latest_order_map:
            latest_order_map[order.customer_phone] = order

    enriched = []
    for ticket in ticket_list:
        latest_order = latest_order_map.get(ticket.customer_phone) or ticket.order
        is_delayed = latest_order.is_delayed_shipment if latest_order else False
        open_count = open_count_map.get(ticket.customer_phone, 0)
        has_multiple_open = open_count > 1

        suggested_reply = build_suggested_reply(
            ticket=ticket,
            latest_order=latest_order,
            is_delayed=is_delayed,
            multiple_open_tickets=has_multiple_open,
        )

        enriched.append({
            'ticket': ticket,
            'latest_order': latest_order,
            'is_delayed_order': is_delayed,
            'open_ticket_count': open_count,
            'has_multiple_open_tickets': has_multiple_open,
            'suggested_reply': suggested_reply,
        })

    return enriched


def get_dashboard_metrics() -> dict:
    """Compute live summary metrics for the Operations Dashboard using indexed counts."""
    cutoff_7_days = timezone.now() - timedelta(days=7)

    total_orders = Order.objects.count()
    packed_count = Order.objects.filter(status=Order.STATUS_PACKED).count()
    shipped_count = Order.objects.filter(status=Order.STATUS_SHIPPED).count()
    delivered_count = Order.objects.filter(status=Order.STATUS_DELIVERED).count()
    returned_count = Order.objects.filter(status=Order.STATUS_RETURNED).count()

    delayed_shipments = Order.objects.filter(
        status=Order.STATUS_SHIPPED,
    ).filter(
        Q(shipped_at__lt=cutoff_7_days) | Q(shipped_at__isnull=True, created_at__lt=cutoff_7_days)
    ).count()

    open_tickets = Ticket.objects.filter(status=Ticket.STATUS_OPEN).count()
    multi_ticket_customers = (
        Ticket.objects.filter(status=Ticket.STATUS_OPEN)
        .values('customer_phone')
        .annotate(open_cnt=Count('id'))
        .filter(open_cnt__gt=1)
        .count()
    )

    return {
        'total_orders': total_orders,
        'packed_count': packed_count,
        'shipped_count': shipped_count,
        'delivered_count': delivered_count,
        'returned_count': returned_count,
        'delayed_shipments': delayed_shipments,
        'open_tickets': open_tickets,
        'multi_ticket_customers': multi_ticket_customers,
    }
