from django.contrib import admin

from .models import Category, Product


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'is_active', 'created_at')
    list_filter = ('is_active',)
    search_fields = ('name', 'slug', 'description')
    prepopulated_fields = {'slug': ('name',)}
    readonly_fields = ('created_at', 'updated_at')


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        'name',
        'sku',
        'seller',
        'category',
        'price',
        'discount_price',
        'stock_quantity',
        'is_active',
        'created_at',
    )
    list_filter = ('is_active', 'category', 'seller')
    search_fields = ('name', 'sku', 'slug', 'description', 'seller__email')
    prepopulated_fields = {'slug': ('name',)}
    readonly_fields = ('created_at', 'updated_at')
    list_select_related = ('seller', 'category')
