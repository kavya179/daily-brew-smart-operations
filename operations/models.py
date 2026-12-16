"""
Database models for Part C – Customer Support & Order Management Tool.
Includes explicit database indexes on phone, order_id, AWB, status, and created_at
for fast lookups as order volume grows.
"""

from datetime import timedelta

from django.db import models
from django.utils import timezone


class Order(models.Model):
    """Represents a Daily Brew customer order."""

    STATUS_PACKED = 'Packed'
    STATUS_SHIPPED = 'Shipped'
    STATUS_DELIVERED = 'Delivered'
    STATUS_RETURNED = 'Returned'

    STATUS_CHOICES = [
        (STATUS_PACKED, 'Packed'),
        (STATUS_SHIPPED, 'Shipped'),
        (STATUS_DELIVERED, 'Delivered'),
        (STATUS_RETURNED, 'Returned'),
    ]

    order_id = models.CharField(max_length=24, unique=True, db_index=True)
    customer_name = models.CharField(max_length=120)
    customer_phone = models.CharField(max_length=20, db_index=True)
    customer_email = models.EmailField(blank=True)
    product_summary = models.CharField(max_length=255)
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)
    city = models.CharField(max_length=80, blank=True)
    pincode = models.CharField(max_length=12, blank=True)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_PACKED,
        db_index=True,
    )
    courier_name = models.CharField(max_length=80, blank=True)
    awb_number = models.CharField(max_length=40, blank=True, db_index=True)
    shipped_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=['customer_phone', '-created_at'], name='idx_order_phone_created'),
            models.Index(fields=['order_id'], name='idx_order_id'),
            models.Index(fields=['awb_number'], name='idx_order_awb'),
            models.Index(fields=['status'], name='idx_order_status'),
            models.Index(fields=['created_at'], name='idx_order_created'),
        ]

    def __str__(self) -> str:
        return f"{self.order_id} ({self.customer_phone} – {self.status})"

    @property
    def is_delayed_shipment(self) -> bool:
        """
        Flag orders that were shipped more than 7 days ago and are not yet delivered.
        Returned and Packed orders are excluded.
        """
        if self.status != self.STATUS_SHIPPED:
            return False
        reference_time = self.shipped_at or self.created_at
        return reference_time < (timezone.now() - timedelta(days=7))


class Ticket(models.Model):
    """Represents a customer support ticket linked by customer phone (and optional order)."""

    STATUS_OPEN = 'Open'
    STATUS_RESOLVED = 'Resolved'

    STATUS_CHOICES = [
        (STATUS_OPEN, 'Open'),
        (STATUS_RESOLVED, 'Resolved'),
    ]

    PRIORITY_CHOICES = [
        ('Low', 'Low'),
        ('Medium', 'Medium'),
        ('High', 'High'),
    ]

    ticket_id = models.CharField(max_length=24, unique=True, db_index=True)
    customer_name = models.CharField(max_length=120)
    customer_phone = models.CharField(max_length=20, db_index=True)
    subject = models.CharField(max_length=200)
    message = models.TextField()
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_OPEN,
        db_index=True,
    )
    priority = models.CharField(max_length=16, choices=PRIORITY_CHOICES, default='Medium')
    order = models.ForeignKey(
        Order,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='tickets',
    )
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=['status', '-created_at'], name='idx_ticket_status_created'),
            models.Index(fields=['customer_phone', 'status'], name='idx_ticket_phone_status'),
        ]

    def __str__(self) -> str:
        return f"{self.ticket_id} ({self.customer_phone} – {self.status})"
