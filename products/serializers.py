from rest_framework import serializers

from .models import Category, Product


class CategorySerializer(serializers.ModelSerializer):
    """Serializer for product categories."""

    product_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Category
        fields = (
            'id',
            'name',
            'slug',
            'description',
            'is_active',
            'product_count',
            'created_at',
            'updated_at',
        )
        read_only_fields = (
            'id',
            'slug',
            'product_count',
            'created_at',
            'updated_at',
        )

    def validate_name(self, value):
        name = value.strip()
        if not name:
            raise serializers.ValidationError('Category name cannot be blank.')
        return name


class ProductSerializer(serializers.ModelSerializer):
    """Serializer for seller-owned products."""

    seller = serializers.PrimaryKeyRelatedField(read_only=True)
    seller_email = serializers.EmailField(source='seller.email', read_only=True)
    category = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(),
        allow_null=True,
        required=False,
    )
    category_name = serializers.CharField(
        source='category.name',
        read_only=True,
        default=None,
    )
    category_slug = serializers.CharField(
        source='category.slug',
        read_only=True,
        default=None,
    )
    in_stock = serializers.ReadOnlyField()

    class Meta:
        model = Product
        fields = (
            'id',
            'seller',
            'seller_email',
            'category',
            'category_name',
            'category_slug',
            'name',
            'slug',
            'sku',
            'description',
            'price',
            'discount_price',
            'stock_quantity',
            'in_stock',
            'image_url',
            'is_active',
            'created_at',
            'updated_at',
        )
        read_only_fields = (
            'id',
            'seller',
            'seller_email',
            'category_name',
            'category_slug',
            'slug',
            'in_stock',
            'created_at',
            'updated_at',
        )

    def validate_name(self, value):
        name = value.strip()
        if not name:
            raise serializers.ValidationError('Product name cannot be blank.')
        return name

    def validate_sku(self, value):
        sku = value.strip()
        if not sku:
            raise serializers.ValidationError('SKU cannot be blank.')
        return sku

    def validate(self, attrs):
        price = attrs.get('price', self.instance.price if self.instance else None)
        discount_price = attrs.get(
            'discount_price',
            self.instance.discount_price if self.instance else None,
        )
        if discount_price is not None and price is not None and discount_price >= price:
            raise serializers.ValidationError(
                {'discount_price': 'Discount price must be less than the regular price.'}
            )
        return attrs
