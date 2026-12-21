from django.core.management.base import BaseCommand

from products.models import Category

SAMPLE_CATEGORIES = [
    ('Electronics', 'Smartphones, laptops, audio devices, cameras, and accessories.'),
    ('Fashion & Apparel', 'Men, women, and kids clothing including casual, formal, and ethnic wear.'),
    ('Footwear', 'Sneakers, running shoes, sandals, boots, and formal shoes.'),
    ('Home & Kitchen', 'Cookware, appliances, tableware, bedding, and home essentials.'),
    ('Furniture', 'Sofas, beds, tables, chairs, desks, and storage furniture.'),
    ('Beauty & Personal Care', 'Skincare, haircare, makeup, fragrances, and grooming products.'),
    ('Health & Wellness', 'Vitamins, supplements, medical essentials, and personal wellness items.'),
    ('Grocery & Gourmet', 'Staples, packaged foods, snacks, beverages, and organic products.'),
    ('Sports & Outdoors', 'Fitness gear, sportswear, camping, cycling, and outdoor equipment.'),
    ('Books & Stationery', 'Fiction, non-fiction, textbooks, notebooks, and writing supplies.'),
    ('Toys & Games', 'Board games, puzzles, educational toys, and action figures.'),
    ('Baby & Kids', 'Diapers, baby care, feeding essentials, strollers, and kids gear.'),
    ('Jewelry & Watches', 'Fine jewelry, fashion accessories, wristwatches, and smartwatches.'),
    ('Bags & Luggage', 'Backpacks, handbags, wallets, suitcases, and travel accessories.'),
    ('Automotive', 'Car and bike accessories, helmets, oils, and maintenance tools.'),
    ('Pet Supplies', 'Pet food, treats, toys, grooming items, and accessories.'),
    ('Office Supplies', 'Printers, desk organizers, office stationery, and work essentials.'),
    ('Garden & Outdoor', 'Plants, seeds, planters, lawn care, and patio accessories.'),
    ('Tools & Hardware', 'Power tools, hand tools, electrical supplies, and home improvement.'),
    ('Musical Instruments', 'Guitars, keyboards, drums, microphones, and studio accessories.'),
]


class Command(BaseCommand):
    help = 'Seed sample open-market product categories (safe to run multiple times).'

    def handle(self, *args, **options):
        created_count = 0
        existing_count = 0

        for name, description in SAMPLE_CATEGORIES:
            _, created = Category.objects.get_or_create(
                name=name,
                defaults={
                    'description': description,
                    'is_active': True,
                },
            )
            if created:
                created_count += 1
            else:
                existing_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f'Done: {created_count} created, {existing_count} already existed.'
            )
        )
