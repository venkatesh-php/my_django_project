from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path


def api_root(request):
    return JsonResponse(
        {
            'status': 'ok',
            'message': 'Django Auth API is running.',
            'endpoints': {
                'register': '/api/auth/register/',
                'login': '/api/auth/login/',
                'logout': '/api/auth/logout/',
                'token_refresh': '/api/auth/token/refresh/',
                'token_verify': '/api/auth/token/verify/',
                'profile': '/api/auth/me/',
                'delete_account': '/api/auth/me/delete/',
                'change_password': '/api/auth/change-password/',
                'password_reset': '/api/auth/password-reset/',
                'password_reset_confirm': '/api/auth/password-reset/confirm/',
                'verify_email': '/api/auth/verify-email/',
                'resend_verification': '/api/auth/resend-verification/',
                'social_google': '/api/auth/social/google/',
                'social_github': '/api/auth/social/github/',
                'groups': '/api/auth/groups/',
                'user_groups': '/api/auth/users/<user_id>/groups/',
                'categories': '/api/products/categories/',
                'products': '/api/products/',
                'my_products': '/api/products/my/',
                'browsable_api_login': '/api-auth/login/',
                'admin': '/admin/',
            },
        }
    )


urlpatterns = [
    path('', api_root, name='api_root'),
    path('admin/', admin.site.urls),
    path('api-auth/', include('rest_framework.urls')),
    path('api/auth/', include('accounts.urls')),
    path('api/products/', include('products.urls')),
]
