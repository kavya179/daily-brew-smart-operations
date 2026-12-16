"""Views for Part C – Customer Support & Order Management Tool."""

from datetime import timedelta
from pathlib import Path
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from assistant.gemini_client import get_gemini_config, is_gemini_configured
from assistant.kb_loader import load_kb_entries
from assistant.models import ChatMessage

from .models import Order, Ticket
from .services import (
    enrich_tickets_with_context,
    get_dashboard_metrics,
    get_product_catalog_with_stats,
    get_sales_and_order_analytics,
    normalize_phone_candidates,
    search_orders,
)


@require_GET
def dashboard_view(request):
    """Render the unified Coffeehouse Dashboard with live SQLite KPIs and sales charts."""
    metrics = get_dashboard_metrics()
    analytics = get_sales_and_order_analytics()
    recent_orders = Order.objects.order_by('-created_at', '-id')[:5]
    open_tickets_qs = Ticket.objects.filter(status=Ticket.STATUS_OPEN).order_by('-created_at', '-id')[:5]
    recent_open_tickets = enrich_tickets_with_context(open_tickets_qs)

    _, gemini_model = get_gemini_config()
    kb_count = len(load_kb_entries())
    chat_count = ChatMessage.objects.count()
    eval_exists = (Path(settings.BASE_DIR) / 'eval' / 'results.json').exists()

    return render(
        request,
        'operations/dashboard.html',
        {
            'metrics': metrics,
            'analytics': analytics,
            'recent_orders': recent_orders,
            'recent_open_tickets': recent_open_tickets,
            'gemini_configured': is_gemini_configured(),
            'gemini_model': gemini_model,
            'kb_count': kb_count,
            'chat_count': chat_count,
            'eval_exists': eval_exists,
        },
    )


@require_GET
def products_view(request):
    """Display Daily Brew products grounded in /kb catalog with live SQLite order stats."""
    query = (request.GET.get('q') or '').strip()
    category = (request.GET.get('category') or '').strip()
    products = get_product_catalog_with_stats(query=query, category=category)
    return render(
        request,
        'operations/products.html',
        {
            'products': products,
            'query': query,
            'category': category,
            'categories': ['Cold Brew', 'Roasted & Instant'],
        },
    )


@require_GET
def settings_view(request):
    """Display live workspace configuration, Gemini status, and SQLite health summary."""
    _, gemini_model = get_gemini_config()
    metrics = get_dashboard_metrics()
    return render(
        request,
        'operations/settings.html',
        {
            'gemini_configured': is_gemini_configured(),
            'gemini_model': gemini_model,
            'debug_mode': settings.DEBUG,
            'kb_count': len(load_kb_entries()),
            'chat_count': ChatMessage.objects.count(),
            'metrics': metrics,
            'eval_exists': (Path(settings.BASE_DIR) / 'eval' / 'results.json').exists(),
        },
    )


@require_GET
def orders_view(request):
    """
    Search and paginate orders by customer phone, Order ID, or AWB/tracking number.
    Matching orders are always displayed newest first.
    """
    query = (request.GET.get('q') or '').strip()
    status_filter = (request.GET.get('status') or '').strip()
    delayed_only = request.GET.get('delayed') == '1'
    search_error = ''

    if len(query) > 64:
        search_error = 'Search query is too long (maximum 64 characters).'
        orders_qs = Order.objects.none()
    else:
        orders_qs = search_orders(query=query, status_filter=status_filter)
        if delayed_only:
            cutoff = timezone.now() - timedelta(days=7)
            orders_qs = orders_qs.filter(status=Order.STATUS_SHIPPED).filter(
                Q(shipped_at__lt=cutoff) | Q(shipped_at__isnull=True, created_at__lt=cutoff)
            )

    paginator = Paginator(orders_qs, 25)
    page_obj = paginator.get_page(request.GET.get('page'))
    params = {}
    if query:
        params['q'] = query
    if status_filter:
        params['status'] = status_filter
    if delayed_only:
        params['delayed'] = '1'
    extra_query = f'{urlencode(params)}&' if params else ''

    return render(
        request,
        'operations/orders.html',
        {
            'page_obj': page_obj,
            'total_matching': paginator.count,
            'query': query,
            'status_filter': status_filter,
            'delayed_only': delayed_only,
            'status_choices': Order.STATUS_CHOICES,
            'search_error': search_error,
            'extra_query': extra_query,
        },
    )


@require_GET
def tickets_view(request):
    """
    Display support tickets (Open by default), enriched with each customer's
    latest order, operational flags, and editable deterministic suggested reply.
    """
    status_filter = (request.GET.get('status') or Ticket.STATUS_OPEN).strip()
    query = (request.GET.get('q') or '').strip()

    tickets_qs = Ticket.objects.all()
    if status_filter in (Ticket.STATUS_OPEN, Ticket.STATUS_RESOLVED):
        tickets_qs = tickets_qs.filter(status=status_filter)

    if query:
        phone_candidates = normalize_phone_candidates(query)
        tickets_qs = tickets_qs.filter(
            Q(ticket_id__iexact=query)
            | Q(ticket_id__istartswith=query)
            | Q(customer_phone__in=phone_candidates)
        )

    tickets_qs = tickets_qs.order_by('-created_at', '-id')
    paginator = Paginator(tickets_qs, 10)
    page_obj = paginator.get_page(request.GET.get('page'))

    enriched_tickets = enrich_tickets_with_context(page_obj.object_list)
    params = {'status': status_filter}
    if query:
        params['q'] = query
    extra_query = f'{urlencode(params)}&'

    return render(
        request,
        'operations/tickets.html',
        {
            'page_obj': page_obj,
            'enriched_tickets': enriched_tickets,
            'total_matching': paginator.count,
            'status_filter': status_filter,
            'query': query,
            'extra_query': extra_query,
        },
    )


@require_POST
def toggle_ticket_status_view(request, ticket_id: str):
    """Allow support staff to mark an open ticket as Resolved or reopen a resolved ticket."""
    ticket = get_object_or_404(Ticket, ticket_id=ticket_id)
    if ticket.status == Ticket.STATUS_OPEN:
        ticket.status = Ticket.STATUS_RESOLVED
        messages.success(request, f"Ticket {ticket.ticket_id} marked as Resolved.")
    else:
        ticket.status = Ticket.STATUS_OPEN
        messages.info(request, f"Ticket {ticket.ticket_id} reopened.")
    ticket.save(update_fields=['status', 'updated_at'])

    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER')
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        return redirect(next_url)
    return redirect('operations:tickets')
