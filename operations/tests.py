"""Comprehensive unit and integration tests for Part C – Operations Management."""

from datetime import timedelta
from decimal import Decimal

from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from operations.models import Order, Ticket
from operations.seed_data import seed_sample_operations_data
from operations.services import (
    build_suggested_reply,
    enrich_tickets_with_context,
    search_orders,
)


class OrderSearchAndFlagTests(TestCase):
    def setUp(self):
        now = timezone.now()
        # Same customer with 2 orders: older Shipped (>7d delayed) and newer Packed
        self.older_order = Order.objects.create(
            order_id='DB-20001',
            customer_name='Ananya Sharma',
            customer_phone='9876543210',
            product_summary='Classic Black Cold Brew',
            total_amount=Decimal('540.00'),
            status=Order.STATUS_SHIPPED,
            courier_name='Delhivery',
            awb_number='DLV111222333',
            shipped_at=now - timedelta(days=9),
            created_at=now - timedelta(days=10),
        )
        self.newer_order = Order.objects.create(
            order_id='DB-20002',
            customer_name='Ananya Sharma',
            customer_phone='9876543210',
            product_summary='Coorg Estate Medium Roast 250g',
            total_amount=Decimal('420.00'),
            status=Order.STATUS_PACKED,
            created_at=now - timedelta(hours=3),
        )
        self.delivered_old_order = Order.objects.create(
            order_id='DB-20003',
            customer_name='Rohan Verma',
            customer_phone='9812345678',
            product_summary='Hazelnut Cold Brew',
            total_amount=Decimal('620.00'),
            status=Order.STATUS_DELIVERED,
            courier_name='Bluedart',
            awb_number='BLD999888777',
            shipped_at=now - timedelta(days=12),
            created_at=now - timedelta(days=13),
        )

    def test_search_by_phone_returns_newest_first(self):
        results = list(search_orders('+91 9876543210'))
        self.assertEqual([o.order_id for o in results], ['DB-20002', 'DB-20001'])

    def test_search_by_order_id_and_awb(self):
        by_id = list(search_orders('DB-20003'))
        self.assertEqual(len(by_id), 1)
        self.assertEqual(by_id[0].customer_name, 'Rohan Verma')

        by_awb = list(search_orders('DLV111222333'))
        self.assertEqual(len(by_awb), 1)
        self.assertEqual(by_awb[0].order_id, 'DB-20001')

    def test_delayed_shipment_flag(self):
        self.assertTrue(self.older_order.is_delayed_shipment)
        self.assertFalse(self.newer_order.is_delayed_shipment)
        # Delivered order shipped >7d ago must NOT be flagged as delayed
        self.assertFalse(self.delivered_old_order.is_delayed_shipment)

    def test_order_and_ticket_indexes_defined(self):
        order_index_fields = [tuple(idx.fields) for idx in Order._meta.indexes]
        self.assertIn(('customer_phone', '-created_at'), order_index_fields)
        self.assertIn(('order_id',), order_index_fields)
        self.assertIn(('awb_number',), order_index_fields)
        self.assertIn(('status',), order_index_fields)
        self.assertIn(('created_at',), order_index_fields)


class TicketEnrichmentAndSuggestedReplyTests(TestCase):
    def setUp(self):
        now = timezone.now()
        self.packed_order = Order.objects.create(
            order_id='DB-30001',
            customer_name='Priya Nair',
            customer_phone='9900112233',
            product_summary='Cold Brew Concentrate 500ml',
            total_amount=Decimal('450.00'),
            status=Order.STATUS_PACKED,
            created_at=now - timedelta(hours=6),
        )
        self.shipped_delayed_order = Order.objects.create(
            order_id='DB-30002',
            customer_name='Vikram Patel',
            customer_phone='9911223344',
            product_summary='Chikmagalur Dark Espresso 250g',
            total_amount=Decimal('440.00'),
            status=Order.STATUS_SHIPPED,
            courier_name='Xpressbees',
            awb_number='XPB444555666',
            shipped_at=now - timedelta(days=10),
            created_at=now - timedelta(days=11),
        )
        self.delivered_order = Order.objects.create(
            order_id='DB-30003',
            customer_name='Meera Iyer',
            customer_phone='9922334455',
            product_summary='Vanilla Oat Cold Brew',
            total_amount=Decimal('680.00'),
            status=Order.STATUS_DELIVERED,
            courier_name='Bluedart',
            awb_number='BLD123123123',
            shipped_at=now - timedelta(days=5),
            created_at=now - timedelta(days=6),
        )
        self.returned_order = Order.objects.create(
            order_id='DB-30004',
            customer_name='Kabir Gupta',
            customer_phone='9933445566',
            product_summary='Classic Instant Arabica 100g',
            total_amount=Decimal('320.00'),
            status=Order.STATUS_RETURNED,
            courier_name='Shadowfax',
            awb_number='SFX777888999',
            shipped_at=now - timedelta(days=8),
            created_at=now - timedelta(days=9),
        )

        # Two open tickets for Vikram to trigger multiple_open_tickets flag
        self.t_shipped_1 = Ticket.objects.create(
            ticket_id='TKT-9001',
            customer_name='Vikram Patel',
            customer_phone='9911223344',
            subject='Delayed order',
            message='Where is my package?',
            status=Ticket.STATUS_OPEN,
        )
        self.t_shipped_2 = Ticket.objects.create(
            ticket_id='TKT-9002',
            customer_name='Vikram Patel',
            customer_phone='9911223344',
            subject='Second follow up',
            message='Please escalate!',
            status=Ticket.STATUS_OPEN,
        )
        self.t_no_order = Ticket.objects.create(
            ticket_id='TKT-9003',
            customer_name='Unknown Caller',
            customer_phone='9000000000',
            subject='Cannot find order',
            message='Paid via UPI.',
            status=Ticket.STATUS_OPEN,
        )

    def test_deterministic_suggested_replies_cover_all_statuses(self):
        t_dummy = Ticket(ticket_id='TKT-X', customer_name='Tester', customer_phone='9900112233')

        packed_reply = build_suggested_reply(t_dummy, self.packed_order)
        self.assertIn('Packed', packed_reply)
        self.assertIn('being prepared', packed_reply)

        shipped_reply = build_suggested_reply(t_dummy, self.shipped_delayed_order, is_delayed=True)
        self.assertIn('Xpressbees', shipped_reply)
        self.assertIn('XPB444555666', shipped_reply)
        self.assertIn('over 7 days', shipped_reply)

        delivered_reply = build_suggested_reply(t_dummy, self.delivered_order)
        self.assertIn('Delivered', delivered_reply)
        self.assertIn('check', delivered_reply.lower())

        returned_reply = build_suggested_reply(t_dummy, self.returned_order)
        self.assertIn('Returned', returned_reply)
        self.assertIn('refund', returned_reply.lower())

        no_order_reply = build_suggested_reply(self.t_no_order, None)
        self.assertIn('Order ID', no_order_reply)

    def test_ticket_enrichment_sets_delay_and_multi_ticket_flags(self):
        enriched = enrich_tickets_with_context([self.t_shipped_1, self.t_no_order])
        first, second = enriched[0], enriched[1]

        self.assertEqual(first['latest_order'].order_id, 'DB-30002')
        self.assertTrue(first['is_delayed_order'])
        self.assertTrue(first['has_multiple_open_tickets'])
        self.assertEqual(first['open_ticket_count'], 2)

        self.assertIsNone(second['latest_order'])
        self.assertFalse(second['is_delayed_order'])
        self.assertFalse(second['has_multiple_open_tickets'])


class SeedAndViewsIntegrationTests(TestCase):
    def setUp(self):
        self.client = Client(HTTP_HOST='127.0.0.1')

    def test_seed_generates_1000_orders_and_views_paginate(self):
        stats = seed_sample_operations_data(num_orders=1000, reset=True)
        self.assertFalse(stats['skipped'])
        self.assertEqual(Order.objects.count(), 1000)
        self.assertGreaterEqual(Ticket.objects.count(), 20)

        # Dashboard renders with live metrics
        dash_resp = self.client.get(reverse('operations:dashboard'))
        self.assertEqual(dash_resp.status_code, 200)
        self.assertContains(dash_resp, '1000')

        # Orders page pagination & empty state
        orders_resp = self.client.get(reverse('operations:orders'))
        self.assertEqual(orders_resp.status_code, 200)
        self.assertEqual(len(orders_resp.context['page_obj']), 25)

        empty_resp = self.client.get(reverse('operations:orders'), {'q': 'NONEXISTENT-99999'})
        self.assertEqual(empty_resp.status_code, 200)
        self.assertContains(empty_resp, 'No matching orders found')

        # Tickets page & status toggle
        tickets_resp = self.client.get(reverse('operations:tickets'))
        self.assertEqual(tickets_resp.status_code, 200)
        first_ticket = Ticket.objects.filter(status=Ticket.STATUS_OPEN).first()
        self.assertIsNotNone(first_ticket)

        toggle_resp = self.client.post(
            reverse('operations:toggle_ticket_status', args=[first_ticket.ticket_id])
        )
        self.assertEqual(toggle_resp.status_code, 302)
        first_ticket.refresh_from_db()
        self.assertEqual(first_ticket.status, Ticket.STATUS_RESOLVED)

    def test_resolved_ticket_does_not_trigger_multiple_open_flag_and_blocks_open_redirect(self):
        Ticket.objects.create(
            ticket_id='TKT-9101',
            customer_name='Riya Sen',
            customer_phone='9800011122',
            subject='Open issue',
            message='Need update',
            status=Ticket.STATUS_OPEN,
        )
        Ticket.objects.create(
            ticket_id='TKT-9102',
            customer_name='Riya Sen',
            customer_phone='9800011122',
            subject='Old resolved issue',
            message='Already closed',
            status=Ticket.STATUS_RESOLVED,
        )
        open_tkt = Ticket.objects.get(ticket_id='TKT-9101')
        enriched = enrich_tickets_with_context([open_tkt])
        self.assertEqual(enriched[0]['open_ticket_count'], 1)
        self.assertFalse(enriched[0]['has_multiple_open_tickets'])

        # Attempt open redirect via //evil.com on toggle endpoint
        resp = self.client.post(
            reverse('operations:toggle_ticket_status', args=['TKT-9101']),
            data={'next': '//evil.com/phish'},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp['Location'], reverse('operations:tickets'))

    def test_create_ticket_and_product_catalog_coverage(self):
        seed_sample_operations_data(num_orders=1000, reset=True)
        from operations.services import get_product_catalog_with_stats, get_sales_and_order_analytics

        catalog = get_product_catalog_with_stats()
        analytics = get_sales_and_order_analytics()
        self.assertEqual(sum(item['orders_count'] for item in catalog), 1000)
        self.assertEqual(sum(item['total_revenue'] for item in catalog), analytics['total_revenue'])

        # Valid ticket creation via POST
        before_count = Ticket.objects.count()
        some_order = Order.objects.first()
        create_resp = self.client.post(
            reverse('operations:create_ticket'),
            data={
                'customer_name': some_order.customer_name,
                'customer_phone': f'+91 {some_order.customer_phone}',
                'priority': 'High',
                'subject': 'Need invoice copy',
                'message': 'Please share GST invoice for my recent order.',
            },
        )
        self.assertEqual(create_resp.status_code, 302)
        self.assertEqual(Ticket.objects.count(), before_count + 1)
        newest_ticket = Ticket.objects.order_by('-id').first()
        self.assertEqual(newest_ticket.customer_phone, some_order.customer_phone)
        self.assertIsNotNone(newest_ticket.order)

        # Invalid phone rejected cleanly
        bad_resp = self.client.post(
            reverse('operations:create_ticket'),
            data={
                'customer_name': 'Bad Phone',
                'customer_phone': '123',
                'subject': 'Test',
                'message': 'Test',
            },
        )
        self.assertEqual(bad_resp.status_code, 302)
        self.assertEqual(Ticket.objects.count(), before_count + 1)
