from decimal import Decimal, InvalidOperation

from django.db.models import Count, Q
from rest_framework import generics
from rest_framework.exceptions import ValidationError

from .models import Category, Product
from .permissions import (
    IsAdminOrReadOnly,
    IsAdminOrSellerOwnerOrReadOnly,
    IsSellerOrAdmin,
    is_admin_user,
    is_seller_user,
)
from .serializers import CategorySerializer, ProductSerializer

ALLOWED_ORDERINGS = {
    'price',
    '-price',
    'name',
    '-name',
    'stock_quantity',
    '-stock_quantity',
    'created_at',
    '-created_at',
}


def _parse_bool(value):
    lowered = value.strip().lower()
    if lowered in ('true', '1', 'yes'):
        return True
    if lowered in ('false', '0', 'no'):
        return False
    return None


def _parse_decimal(value, param_name):
    try:
        return Decimal(value)
    except (InvalidOperation, TypeError):
        raise ValidationError({param_name: f'Invalid decimal value for {param_name}.'})


def _apply_product_filters(queryset, params, *, allow_seller_filter=False):
    search = params.get('search', '').strip()
    if search:
        queryset = queryset.filter(
            Q(name__icontains=search)
            | Q(description__icontains=search)
            | Q(sku__icontains=search)
        )

    category = params.get('category', '').strip()
    if category:
        if category.isdigit():
            queryset = queryset.filter(category_id=int(category))
        else:
            queryset = queryset.filter(category__slug=category)

    in_stock = params.get('in_stock')
    if in_stock is not None:
        parsed = _parse_bool(in_stock)
        if parsed is True:
            queryset = queryset.filter(stock_quantity__gt=0)
        elif parsed is False:
            queryset = queryset.filter(stock_quantity=0)

    is_active = params.get('is_active')
    if is_active is not None:
        parsed = _parse_bool(is_active)
        if parsed is not None:
            queryset = queryset.filter(is_active=parsed)

    min_price = params.get('min_price')
    if min_price not in (None, ''):
        queryset = queryset.filter(price__gte=_parse_decimal(min_price, 'min_price'))

    max_price = params.get('max_price')
    if max_price not in (None, ''):
        queryset = queryset.filter(price__lte=_parse_decimal(max_price, 'max_price'))

    if allow_seller_filter:
        seller = params.get('seller', '').strip()
        if seller:
            if not seller.isdigit():
                raise ValidationError({'seller': 'seller must be a numeric user ID.'})
            queryset = queryset.filter(seller_id=int(seller))

    ordering = params.get('ordering', '').strip()
    if ordering in ALLOWED_ORDERINGS:
        queryset = queryset.order_by(ordering)

    return queryset


class CategoryListCreateView(generics.ListCreateAPIView):
    """List categories publicly; allow admins to create new categories."""

    serializer_class = CategorySerializer
    permission_classes = (IsAdminOrReadOnly,)

    def get_queryset(self):
        user = self.request.user
        if is_admin_user(user):
            return Category.objects.annotate(product_count=Count('products')).order_by('name')
        return (
            Category.objects.filter(is_active=True)
            .annotate(
                product_count=Count('products', filter=Q(products__is_active=True))
            )
            .order_by('name')
        )


class CategoryDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve a category publicly; allow admins to update or delete it."""

    serializer_class = CategorySerializer
    permission_classes = (IsAdminOrReadOnly,)

    def get_queryset(self):
        user = self.request.user
        if is_admin_user(user):
            return Category.objects.annotate(product_count=Count('products'))
        return Category.objects.filter(is_active=True).annotate(
            product_count=Count('products', filter=Q(products__is_active=True))
        )


class ProductListCreateView(generics.ListCreateAPIView):
    """
    List products and create new products.
    - Admins see all sellers' products (active and inactive).
    - Sellers can pass ?mine=true (or use /api/products/my/) to see all their own products.
    - Public/regular users see active products only.
    - Admins and 'seller' group users may create products.
    """

    serializer_class = ProductSerializer
    permission_classes = (IsAdminOrSellerOwnerOrReadOnly,)

    def get_queryset(self):
        user = self.request.user
        admin = is_admin_user(user)
        queryset = Product.objects.select_related('seller', 'category')

        mine = _parse_bool(self.request.query_params.get('mine', ''))
        if admin:
            if mine is True:
                queryset = queryset.filter(seller=user)
        elif mine is True and is_seller_user(user):
            queryset = queryset.filter(seller=user)
        else:
            queryset = queryset.filter(is_active=True)

        return _apply_product_filters(
            queryset,
            self.request.query_params,
            allow_seller_filter=admin,
        )

    def perform_create(self, serializer):
        serializer.save(seller=self.request.user)


class MyProductListView(generics.ListAPIView):
    """List all products owned by the authenticated seller (or admin)."""

    serializer_class = ProductSerializer
    permission_classes = (IsSellerOrAdmin,)

    def get_queryset(self):
        queryset = Product.objects.select_related('seller', 'category').filter(
            seller=self.request.user
        )
        return _apply_product_filters(queryset, self.request.query_params)


class ProductDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    Retrieve, update, or delete a product.
    - Admins have full control over all sellers' products.
    - 'seller' group users have full control only over their own products.
    - Public/regular users can only read active products.
    """

    serializer_class = ProductSerializer
    permission_classes = (IsAdminOrSellerOwnerOrReadOnly,)

    def get_queryset(self):
        user = self.request.user
        base = Product.objects.select_related('seller', 'category')
        if is_admin_user(user):
            return base
        if user.is_authenticated:
            return base.filter(Q(is_active=True) | Q(seller=user))
        return base.filter(is_active=True)
