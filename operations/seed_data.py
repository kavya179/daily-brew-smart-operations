"""
Realistic sample data generator for Daily Brew – Part C.
Generates 1,000 realistic orders and 28 sample support tickets covering all
required statuses, >7-day delayed shipments, multi-ticket customers, and no-order edge cases.
"""

import random
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from .models import Order, Ticket

FIRST_NAMES = [
    'Aarav', 'Ananya', 'Rohan', 'Priya', 'Vikram', 'Neha', 'Kabir', 'Meera',
    'Siddharth', 'Kavya', 'Aditya', 'Ishita', 'Arjun', 'Sneha', 'Rahul',
    'Divya', 'Karan', 'Pooja', 'Nikhil', 'Riya', 'Manish', 'Tanvi',
]

LAST_NAMES = [
    'Sharma', 'Verma', 'Patel', 'Nair', 'Iyer', 'Reddy', 'Gupta', 'Mehta',
    'Kapoor', 'Joshi', 'Kulkarni', 'Rao', 'Malhotra', 'Singh', 'Das',
]

CITIES_AND_PINCODES = [
    ('Bengaluru', '560001'),
    ('Mumbai', '400001'),
    ('Delhi', '110001'),
    ('Hyderabad', '500001'),
    ('Pune', '411001'),
    ('Chennai', '600001'),
    ('Kolkata', '700001'),
    ('Jaipur', '302001'),
    ('Ahmedabad', '380001'),
    ('Kochi', '682001'),
]

PRODUCTS = [
    ('Classic Black Cold Brew 200ml (Pack of 4)', Decimal('540.00')),
    ('Hazelnut Cold Brew 200ml (Pack of 4)', Decimal('620.00')),
    ('Vanilla Oat Cold Brew 200ml (Pack of 4)', Decimal('680.00')),
    ('Cold Brew Concentrate 500ml', Decimal('450.00')),
    ('Coorg Estate Medium Roast 250g (Whole Bean)', Decimal('420.00')),
    ('Coorg Estate Medium Roast 250g (French Press Coarse)', Decimal('420.00')),
    ('Chikmagalur Dark Espresso 250g', Decimal('440.00')),
    ('Classic Instant Arabica 100g Jar', Decimal('320.00')),
    ('Starter Tasting Combo (Cold Brew + Roast 250g)', Decimal('799.00')),
]

COURIERS = [
    ('Delhivery', 'DLV'),
    ('Bluedart', 'BLD'),
    ('Xpressbees', 'XPB'),
    ('Shadowfax', 'SFX'),
]


def seed_sample_operations_data(
    num_orders: int = 1000,
    reset: bool = False,
) -> dict:
    """
    Create ~1,000 realistic sample orders and sample tickets in SQLite.
    If orders already exist and reset=False, skips seeding to stay idempotent.
    """
    if reset:
        Ticket.objects.all().delete()
        Order.objects.all().delete()
    elif Order.objects.exists():
        return {
            'skipped': True,
            'orders_created': 0,
            'tickets_created': 0,
            'total_orders': Order.objects.count(),
            'total_tickets': Ticket.objects.count(),
        }

    rng = random.Random(42)
    now = timezone.now()

    # Build a pool of ~450 customers so many customers have multiple repeat orders
    customers = []
    used_phones = set()
    for idx in range(450):
        name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
        while True:
            prefix = rng.choice(['98', '97', '99', '96', '88', '70'])
            phone = f"{prefix}{rng.randint(10000000, 99999999)}"
            if phone not in used_phones:
                used_phones.add(phone)
                break
        email = f"{name.lower().replace(' ', '.')}.{idx}@example.com"
        city, pincode = rng.choice(CITIES_AND_PINCODES)
        customers.append((name, phone, email, city, pincode))

    orders_to_create = []
    for i in range(1, num_orders + 1):
        order_id = f"DB-{10000 + i}"
        name, phone, email, city, pincode = rng.choice(customers)
        product_name, amount = rng.choice(PRODUCTS)

        # Ensure ~45 shipped orders are >7 days old (delayed) for realistic operations flags
        if i <= 45:
            status = Order.STATUS_SHIPPED
            days_ago = rng.randint(8, 18)
            created_at = now - timedelta(days=days_ago + 1, hours=rng.randint(1, 12))
            shipped_at = now - timedelta(days=days_ago, hours=rng.randint(1, 10))
        else:
            status = rng.choices(
                [
                    Order.STATUS_DELIVERED,
                    Order.STATUS_SHIPPED,
                    Order.STATUS_PACKED,
                    Order.STATUS_RETURNED,
                ],
                weights=[52, 24, 16, 8],
                k=1,
            )[0]

            if status == Order.STATUS_PACKED:
                days_ago = rng.randint(0, 2)
                created_at = now - timedelta(days=days_ago, hours=rng.randint(1, 20))
                shipped_at = None
            elif status == Order.STATUS_SHIPPED:
                days_ago = rng.randint(1, 6)
                created_at = now - timedelta(days=days_ago + 1, hours=rng.randint(1, 12))
                shipped_at = now - timedelta(days=days_ago, hours=rng.randint(1, 12))
            else:
                days_ago = rng.randint(3, 28)
                created_at = now - timedelta(days=days_ago + 1, hours=rng.randint(1, 12))
                shipped_at = now - timedelta(days=days_ago, hours=rng.randint(1, 12))

        if status == Order.STATUS_PACKED:
            courier_name = ''
            awb_number = ''
        else:
            courier_name, awb_prefix = rng.choice(COURIERS)
            awb_number = f"{awb_prefix}{700000000 + i}"

        orders_to_create.append(
            Order(
                order_id=order_id,
                customer_name=name,
                customer_phone=phone,
                customer_email=email,
                product_summary=product_name,
                total_amount=amount,
                city=city,
                pincode=pincode,
                status=status,
                courier_name=courier_name,
                awb_number=awb_number,
                shipped_at=shipped_at,
                created_at=created_at,
            )
        )

    with transaction.atomic():
        Order.objects.bulk_create(orders_to_create, batch_size=250)

        # Pick representative latest orders per customer for realistic sample tickets
        latest_by_phone = {}
        for order in Order.objects.order_by('-created_at', '-id'):
            if order.customer_phone not in latest_by_phone:
                latest_by_phone[order.customer_phone] = order

        delayed_orders = [
            o for o in latest_by_phone.values()
            if o.status == Order.STATUS_SHIPPED and o.is_delayed_shipment
        ]
        recent_shipped = [
            o for o in latest_by_phone.values()
            if o.status == Order.STATUS_SHIPPED and not o.is_delayed_shipment
        ]
        packed_orders = [o for o in latest_by_phone.values() if o.status == Order.STATUS_PACKED]
        delivered_orders = [o for o in latest_by_phone.values() if o.status == Order.STATUS_DELIVERED]
        returned_orders = [o for o in latest_by_phone.values() if o.status == Order.STATUS_RETURNED]

        sample_tickets = []
        tkt_seq = 5001

        def add_ticket(name, phone, subject, message, status='Open', priority='Medium', order=None, hours_ago=4):
            nonlocal tkt_seq
            sample_tickets.append(
                Ticket(
                    ticket_id=f"TKT-{tkt_seq}",
                    customer_name=name,
                    customer_phone=phone,
                    subject=subject,
                    message=message,
                    status=status,
                    priority=priority,
                    order=order,
                    created_at=now - timedelta(hours=hours_ago),
                )
            )
            tkt_seq += 1

        # 5 Delayed Shipped (>7d) open tickets
        for idx, order in enumerate(delayed_orders[:5]):
            add_ticket(
                order.customer_name,
                order.customer_phone,
                f"Order {order.order_id} delayed in transit",
                f"Hi, my order {order.order_id} was shipped more than a week ago and still hasn't reached me.",
                status=Ticket.STATUS_OPEN,
                priority='High',
                order=order,
                hours_ago=3 + idx * 4,
            )

        # Create duplicate open tickets for 3 customers to showcase "Multiple Open Tickets" flag
        for idx, order in enumerate(delayed_orders[:2]):
            add_ticket(
                order.customer_name,
                order.customer_phone,
                f"Follow-up on {order.order_id} courier update",
                "Still waiting for tracking movement—please escalate with the courier urgently.",
                status=Ticket.STATUS_OPEN,
                priority='High',
                order=order,
                hours_ago=1 + idx,
            )

        # 4 Recent Shipped open tickets
        for idx, order in enumerate(recent_shipped[:4]):
            add_ticket(
                order.customer_name,
                order.customer_phone,
                "Requesting tracking number / delivery ETA",
                f"When will my order {order.order_id} be delivered? Need the courier AWB.",
                status=Ticket.STATUS_OPEN,
                priority='Medium',
                order=order,
                hours_ago=6 + idx * 3,
            )

        # 3 Packed open tickets (including 1 customer with 2 open tickets)
        for idx, order in enumerate(packed_orders[:3]):
            add_ticket(
                order.customer_name,
                order.customer_phone,
                f"When will order {order.order_id} ship?",
                "My payment went through yesterday—just checking if it has been dispatched yet.",
                status=Ticket.STATUS_OPEN,
                priority='Low',
                order=order,
                hours_ago=10 + idx * 2,
            )
        if packed_orders:
            add_ticket(
                packed_orders[0].customer_name,
                packed_orders[0].customer_phone,
                "Update delivery instructions before dispatch",
                "Please ask the delivery partner to call before arriving.",
                status=Ticket.STATUS_OPEN,
                priority='Medium',
                order=packed_orders[0],
                hours_ago=2,
            )

        # 3 Delivered open tickets
        for idx, order in enumerate(delivered_orders[:3]):
            add_ticket(
                order.customer_name,
                order.customer_phone,
                f"Marked delivered but not found ({order.order_id})",
                "Tracking says delivered today, but I haven't seen the package at my door.",
                status=Ticket.STATUS_OPEN,
                priority='High',
                order=order,
                hours_ago=5 + idx * 5,
            )

        # 2 Returned open tickets
        for idx, order in enumerate(returned_orders[:2]):
            add_ticket(
                order.customer_name,
                order.customer_phone,
                f"Why was order {order.order_id} returned?",
                "I see my parcel marked as Returned. Can you re-ship it or issue a refund?",
                status=Ticket.STATUS_OPEN,
                priority='High',
                order=order,
                hours_ago=14 + idx * 3,
            )

        # 2 Open tickets with NO matching order
        add_ticket(
            "Ritu Deshmukh",
            "9811122233",
            "Payment deducted, cannot find order",
            "UPI payment went through 20 minutes ago from my phone, can you confirm my order?",
            status=Ticket.STATUS_OPEN,
            priority='High',
            order=None,
            hours_ago=1,
        )
        add_ticket(
            "Saurabh Jain",
            "9822233344",
            "Need invoice for gift order",
            "Placed an order via a friend's email—please check using this mobile number.",
            status=Ticket.STATUS_OPEN,
            priority='Low',
            order=None,
            hours_ago=8,
        )

        # 6 Resolved historical tickets
        for idx, order in enumerate(delivered_orders[3:9]):
            add_ticket(
                order.customer_name,
                order.customer_phone,
                f"Address confirmation for {order.order_id}",
                "Confirmed pincode and delivery completed smoothly.",
                status=Ticket.STATUS_RESOLVED,
                priority='Low',
                order=order,
                hours_ago=72 + idx * 12,
            )

        Ticket.objects.bulk_create(sample_tickets)

    return {
        'skipped': False,
        'orders_created': len(orders_to_create),
        'tickets_created': len(sample_tickets),
        'total_orders': Order.objects.count(),
        'total_tickets': Ticket.objects.count(),
    }
