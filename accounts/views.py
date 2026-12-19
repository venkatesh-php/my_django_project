from django.contrib.auth import get_user_model
from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
    TokenVerifyView,
)

from .emails import send_password_reset_email, send_verification_email
from .serializers import (
    ChangePasswordSerializer,
    CustomTokenObtainPairSerializer,
    DeleteAccountSerializer,
    EmailVerificationConfirmSerializer,
    LogoutSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    RegisterSerializer,
    ResendVerificationSerializer,
    UserSerializer,
)

User = get_user_model()


def _blacklist_all_user_tokens(user):
    """Revoke all outstanding refresh tokens for a user."""
    for token in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=token)


class RegisterView(APIView):
    """Register a new user, send a verification email, and return JWT tokens."""

    permission_classes = (AllowAny,)
    throttle_scope = 'auth'

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()

        send_verification_email(user)

        refresh = RefreshToken.for_user(user)
        return Response(
            {
                'message': 'Registration successful. Please verify your email address.',
                'user': UserSerializer(user).data,
                'refresh': str(refresh),
                'access': str(refresh.access_token),
            },
            status=status.HTTP_201_CREATED,
        )


class LoginView(TokenObtainPairView):
    """Authenticate with email and password, returning JWT tokens and user profile."""

    permission_classes = (AllowAny,)
    serializer_class = CustomTokenObtainPairSerializer
    throttle_scope = 'auth'


class CustomTokenRefreshView(TokenRefreshView):
    """Rotate and return a new access (and refresh) JWT token."""

    permission_classes = (AllowAny,)
    throttle_scope = 'auth'


class CustomTokenVerifyView(TokenVerifyView):
    """Verify whether a JWT token is valid."""

    permission_classes = (AllowAny,)
    throttle_scope = 'auth'


class LogoutView(APIView):
    """Blacklist the provided refresh token to log the user out."""

    permission_classes = (IsAuthenticated,)

    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(
            {'message': 'Logged out successfully.'},
            status=status.HTTP_200_OK,
        )


class ProfileView(generics.RetrieveUpdateAPIView):
    """Get or update the currently authenticated user's profile."""

    permission_classes = (IsAuthenticated,)
    serializer_class = UserSerializer

    def get_object(self):
        return self.request.user


class ChangePasswordView(APIView):
    """Change the password of the currently authenticated user."""

    permission_classes = (IsAuthenticated,)

    def post(self, request):
        serializer = ChangePasswordSerializer(
            data=request.data,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        _blacklist_all_user_tokens(user)

        # Issue fresh tokens so the current session can continue seamlessly.
        refresh = RefreshToken.for_user(user)
        return Response(
            {
                'message': 'Password changed successfully. Previous sessions were revoked.',
                'refresh': str(refresh),
                'access': str(refresh.access_token),
            },
            status=status.HTTP_200_OK,
        )


class PasswordResetRequestView(APIView):
    """Request a password reset email without revealing if the account exists."""

    permission_classes = (AllowAny,)
    throttle_scope = 'auth'

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data['email']

        user = User.objects.filter(email=email, is_active=True).first()
        if user is not None:
            send_password_reset_email(user)

        return Response(
            {
                'message': (
                    'If an account with that email exists, a password reset link '
                    'has been sent.'
                )
            },
            status=status.HTTP_200_OK,
        )


class PasswordResetConfirmView(APIView):
    """Confirm a password reset using uid and token."""

    permission_classes = (AllowAny,)
    throttle_scope = 'auth'

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        _blacklist_all_user_tokens(user)

        return Response(
            {'message': 'Password has been reset successfully. You can now log in.'},
            status=status.HTTP_200_OK,
        )


class VerifyEmailView(APIView):
    """Verify a user's email address using uid and token."""

    permission_classes = (AllowAny,)
    throttle_scope = 'auth'

    def post(self, request):
        serializer = EmailVerificationConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()

        message = (
            'Email is already verified.'
            if serializer.validated_data['already_verified']
            else 'Email verified successfully.'
        )
        return Response({'message': message}, status=status.HTTP_200_OK)


class ResendVerificationEmailView(APIView):
    """Resend an email verification link without revealing if the account exists."""

    permission_classes = (AllowAny,)
    throttle_scope = 'auth'

    def post(self, request):
        serializer = ResendVerificationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data['email']

        user = User.objects.filter(email=email, is_active=True).first()
        if user is not None and not user.is_email_verified:
            send_verification_email(user)

        return Response(
            {
                'message': (
                    'If an unverified account with that email exists, a new '
                    'verification link has been sent.'
                )
            },
            status=status.HTTP_200_OK,
        )


class DeleteAccountView(APIView):
    """Permanently delete the authenticated user's account after password check."""

    permission_classes = (IsAuthenticated,)

    def delete(self, request):
        serializer = DeleteAccountSerializer(
            data=request.data,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)

        user = request.user
        _blacklist_all_user_tokens(user)
        user.delete()

        return Response(
            {'message': 'Your account has been deleted.'},
            status=status.HTTP_200_OK,
        )
