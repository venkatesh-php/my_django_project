from django.urls import path

from .views import (
    CategoryDetailView,
    CategoryListCreateView,
    MyProductListView,
    ProductDetailView,
    ProductListCreateView,
)

app_name = 'products'

urlpatterns = [
    # Categories
    path('categories/', CategoryListCreateView.as_view(), name='category_list'),
    path('categories/<int:pk>/', CategoryDetailView.as_view(), name='category_detail'),
    # Products CRUD
    path('my/', MyProductListView.as_view(), name='my_product_list'),
    path('', ProductListCreateView.as_view(), name='product_list'),
    path('<int:pk>/', ProductDetailView.as_view(), name='product_detail'),
]
