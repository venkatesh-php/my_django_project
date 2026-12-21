from django.urls import path

from .views import (
    ChangePasswordView,
    CustomTokenRefreshView,
    CustomTokenVerifyView,
    DeleteAccountView,
    GitHubLoginView,
    GoogleLoginView,
    GroupListView,
    LoginView,
    LogoutView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    ProfileView,
    RegisterView,
    ResendVerificationEmailView,
    UserGroupsView,
    VerifyEmailView,
)

app_name = 'accounts'

urlpatterns = [
    # Registration & session lifecycle
    path('register/', RegisterView.as_view(), name='register'),
    path('login/', LoginView.as_view(), name='login'),
    path('logout/', LogoutView.as_view(), name='logout'),
    path('token/refresh/', CustomTokenRefreshView.as_view(), name='token_refresh'),
    path('token/verify/', CustomTokenVerifyView.as_view(), name='token_verify'),
    # Current user profile & account management
    path('me/', ProfileView.as_view(), name='profile'),
    path('me/delete/', DeleteAccountView.as_view(), name='delete_account'),
    path('change-password/', ChangePasswordView.as_view(), name='change_password'),
    # Password reset flow
    path('password-reset/', PasswordResetRequestView.as_view(), name='password_reset'),
    path(
        'password-reset/confirm/',
        PasswordResetConfirmView.as_view(),
        name='password_reset_confirm',
    ),
    # Email verification flow
    path('verify-email/', VerifyEmailView.as_view(), name='verify_email'),
    path(
        'resend-verification/',
        ResendVerificationEmailView.as_view(),
        name='resend_verification',
    ),
    # Social OAuth login (Google & GitHub)
    path('social/google/', GoogleLoginView.as_view(), name='social_google'),
    path('social/github/', GitHubLoginView.as_view(), name='social_github'),
    # Admin group assignment
    path('groups/', GroupListView.as_view(), name='group_list'),
    path('users/<int:user_id>/groups/', UserGroupsView.as_view(), name='user_groups'),
]
