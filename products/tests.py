from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .models import Category, Product

User = get_user_model()


@override_settings(
    REST_FRAMEWORK={
        'DEFAULT_AUTHENTICATION_CLASSES': (
            'rest_framework_simplejwt.authentication.JWTAuthentication',
            'rest_framework.authentication.SessionAuthentication',
        ),
        'DEFAULT_PERMISSION_CLASSES': (
            'rest_framework.permissions.IsAuthenticated',
        ),
    }
)
class ProductAPITests(APITestCase):
    def setUp(self):
        cache.clear()
        self.category_list_url = reverse('products:category_list')
        self.product_list_url = reverse('products:product_list')
        self.my_product_list_url = reverse('products:my_product_list')
        self.login_url = reverse('accounts:login')

        self.seller_group = Group.objects.create(name='seller')
        self.password = 'Str0ng!Pass123'

        self.admin = User.objects.create_superuser(
            email='admin@example.com',
            password=self.password,
        )
        self.seller1 = User.objects.create_user(
            email='seller1@example.com',
            password=self.password,
        )
        self.seller1.groups.add(self.seller_group)

        self.seller2 = User.objects.create_user(
            email='seller2@example.com',
            password=self.password,
        )
        self.seller2.groups.add(self.seller_group)

        self.buyer = User.objects.create_user(
            email='buyer@example.com',
            password=self.password,
        )

        self.electronics = Category.objects.create(name='Electronics')
        self.books = Category.objects.create(name='Books')
        self.hidden_category = Category.objects.create(name='Hidden', is_active=False)

        self.p1 = Product.objects.create(
            seller=self.seller1,
            category=self.electronics,
            name='Wireless Mouse',
            sku='SKU-001',
            description='Ergonomic wireless mouse',
            price=Decimal('29.99'),
            discount_price=Decimal('24.99'),
            stock_quantity=10,
            is_active=True,
        )
        self.p1_inactive = Product.objects.create(
            seller=self.seller1,
            category=self.electronics,
            name='Draft Keyboard',
            sku='SKU-002',
            price=Decimal('59.99'),
            stock_quantity=0,
            is_active=False,
        )
        self.p2 = Product.objects.create(
            seller=self.seller2,
            category=self.books,
            name='Django Handbook',
            sku='SKU-003',
            description='Practical guide',
            price=Decimal('39.99'),
            stock_quantity=5,
            is_active=True,
        )

    def _authenticate(self, email):
        res = self.client.post(
            self.login_url,
            {'email': email, 'password': self.password},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")

    def test_category_permissions_and_product_count(self):
        # Public sees only active categories
        pub_res = self.client.get(self.category_list_url)
        self.assertEqual(pub_res.status_code, status.HTTP_200_OK)
        names = [c['name'] for c in pub_res.data]
        self.assertEqual(names, ['Books', 'Electronics'])
        elec = next(c for c in pub_res.data if c['name'] == 'Electronics')
        self.assertEqual(elec['product_count'], 1)  # only active p1

        # Seller cannot create categories
        self._authenticate(self.seller1.email)
        seller_create = self.client.post(
            self.category_list_url, {'name': 'Toys'}, format='json'
        )
        self.assertEqual(seller_create.status_code, status.HTTP_403_FORBIDDEN)

        # Admin can create, see inactive, update, and delete
        self._authenticate(self.admin.email)
        admin_list = self.client.get(self.category_list_url)
        self.assertEqual(len(admin_list.data), 3)

        create_res = self.client.post(
            self.category_list_url, {'name': 'Home Decor'}, format='json'
        )
        self.assertEqual(create_res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(create_res.data['slug'], 'home-decor')

        detail_url = reverse(
            'products:category_detail', kwargs={'pk': create_res.data['id']}
        )
        patch_res = self.client.patch(
            detail_url, {'description': 'Decor items'}, format='json'
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_res.data['description'], 'Decor items')

        del_res = self.client.delete(detail_url)
        self.assertEqual(del_res.status_code, status.HTTP_204_NO_CONTENT)

    def test_public_and_buyer_read_only_active_products(self):
        pub_res = self.client.get(self.product_list_url)
        self.assertEqual(pub_res.status_code, status.HTTP_200_OK)
        skus = {p['sku'] for p in pub_res.data}
        self.assertEqual(skus, {'SKU-001', 'SKU-003'})

        # Buyer cannot create, update, delete, or access /my/
        self._authenticate(self.buyer.email)
        create_res = self.client.post(
            self.product_list_url,
            {'name': 'Sneakers', 'sku': 'SKU-999', 'price': '49.99'},
            format='json',
        )
        self.assertEqual(create_res.status_code, status.HTTP_403_FORBIDDEN)

        my_res = self.client.get(self.my_product_list_url)
        self.assertEqual(my_res.status_code, status.HTTP_403_FORBIDDEN)

        p1_url = reverse('products:product_detail', kwargs={'pk': self.p1.id})
        patch_res = self.client.patch(p1_url, {'name': 'Hacked'}, format='json')
        self.assertEqual(patch_res.status_code, status.HTTP_403_FORBIDDEN)

    def test_seller_full_control_over_own_products_only(self):
        self._authenticate(self.seller1.email)

        # Create sets seller automatically to seller1 even if seller field is passed
        create_res = self.client.post(
            self.product_list_url,
            {
                'seller': self.seller2.id,
                'category': self.electronics.id,
                'name': 'Wireless Mouse',
                'sku': 'SKU-010',
                'price': '34.99',
                'stock_quantity': 20,
            },
            format='json',
        )
        self.assertEqual(create_res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(create_res.data['seller'], self.seller1.id)
        self.assertEqual(create_res.data['slug'], 'wireless-mouse-2')
        self.assertTrue(create_res.data['in_stock'])

        # /my/ includes active and inactive products for seller1 only
        my_res = self.client.get(self.my_product_list_url)
        self.assertEqual(my_res.status_code, status.HTTP_200_OK)
        self.assertEqual(
            {p['sku'] for p in my_res.data},
            {'SKU-001', 'SKU-002', 'SKU-010'},
        )

        # ?mine=true on list endpoint also returns seller1's own products
        mine_res = self.client.get(f'{self.product_list_url}?mine=true')
        self.assertEqual(mine_res.status_code, status.HTTP_200_OK)
        self.assertEqual(
            {p['sku'] for p in mine_res.data},
            {'SKU-001', 'SKU-002', 'SKU-010'},
        )

        # Seller1 can update and delete own inactive product
        own_url = reverse('products:product_detail', kwargs={'pk': self.p1_inactive.id})
        patch_own = self.client.patch(own_url, {'is_active': True}, format='json')
        self.assertEqual(patch_own.status_code, status.HTTP_200_OK)
        self.assertTrue(patch_own.data['is_active'])

        del_own = self.client.delete(own_url)
        self.assertEqual(del_own.status_code, status.HTTP_204_NO_CONTENT)

        # Seller1 cannot update or delete seller2's product
        other_url = reverse('products:product_detail', kwargs={'pk': self.p2.id})
        self.assertEqual(self.client.get(other_url).status_code, status.HTTP_200_OK)
        self.assertEqual(
            self.client.patch(other_url, {'price': '1.00'}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.delete(other_url).status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_seller_cannot_view_other_sellers_inactive_product(self):
        self._authenticate(self.seller2.email)
        hidden_url = reverse(
            'products:product_detail', kwargs={'pk': self.p1_inactive.id}
        )
        res = self.client.get(hidden_url)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_admin_can_view_filter_update_and_delete_all_sellers_products(self):
        self._authenticate(self.admin.email)

        all_res = self.client.get(self.product_list_url)
        self.assertEqual(all_res.status_code, status.HTTP_200_OK)
        self.assertEqual(
            {p['sku'] for p in all_res.data},
            {'SKU-001', 'SKU-002', 'SKU-003'},
        )

        by_seller = self.client.get(
            f'{self.product_list_url}?seller={self.seller2.id}'
        )
        self.assertEqual(by_seller.status_code, status.HTTP_200_OK)
        self.assertEqual([p['sku'] for p in by_seller.data], ['SKU-003'])

        # Admin can edit and delete seller1's inactive product and seller2's product
        p2_url = reverse('products:product_detail', kwargs={'pk': self.p2.id})
        patch_res = self.client.patch(p2_url, {'price': '45.00'}, format='json')
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_res.data['price'], '45.00')

        del_res = self.client.delete(p2_url)
        self.assertEqual(del_res.status_code, status.HTTP_204_NO_CONTENT)

    def test_validation_discount_price_and_filters(self):
        self._authenticate(self.seller1.email)

        bad_discount = self.client.post(
            self.product_list_url,
            {
                'name': 'Bad Item',
                'sku': 'SKU-BAD',
                'price': '20.00',
                'discount_price': '25.00',
            },
            format='json',
        )
        self.assertEqual(bad_discount.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('discount_price', bad_discount.data)

        # Partial PATCH lowering price below existing discount_price also fails
        p1_url = reverse('products:product_detail', kwargs={'pk': self.p1.id})
        bad_patch = self.client.patch(p1_url, {'price': '20.00'}, format='json')
        self.assertEqual(bad_patch.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('discount_price', bad_patch.data)

        # Search, category slug, price range, and ordering filters
        filtered = self.client.get(
            f'{self.product_list_url}?category=electronics&search=mouse&min_price=20&max_price=35'
        )
        self.assertEqual(filtered.status_code, status.HTTP_200_OK)
        self.assertEqual([p['sku'] for p in filtered.data], ['SKU-001'])

        ordered = self.client.get(f'{self.product_list_url}?ordering=-price')
        self.assertEqual(ordered.status_code, status.HTTP_200_OK)
        self.assertEqual([p['sku'] for p in ordered.data], ['SKU-003', 'SKU-001'])
