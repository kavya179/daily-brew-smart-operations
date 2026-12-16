"""
Management command to generate 1,000 realistic sample orders and sample support tickets.

Usage:
    python manage.py seed_operations_data
    python manage.py seed_operations_data --reset
    python manage.py seed_operations_data --orders 1000
"""

from django.core.management.base import BaseCommand

from operations.seed_data import seed_sample_operations_data


class Command(BaseCommand):
    help = 'Seed ~1,000 realistic sample orders and sample support tickets into SQLite.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--orders',
            type=int,
            default=1000,
            help='Number of realistic orders to generate (default: 1000).',
        )
        parser.add_argument(
            '--reset',
            action='store_true',
            help='Clear existing Order and Ticket records before seeding.',
        )

    def handle(self, *args, **options):
        result = seed_sample_operations_data(
            num_orders=options['orders'],
            reset=options['reset'],
        )
        if result['skipped']:
            self.stdout.write(
                self.style.WARNING(
                    f"Skipped seeding: {result['total_orders']} orders and "
                    f"{result['total_tickets']} tickets already exist. Use --reset to regenerate."
                )
            )
            return

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {result['orders_created']} orders and "
                f"{result['tickets_created']} support tickets successfully."
            )
        )
