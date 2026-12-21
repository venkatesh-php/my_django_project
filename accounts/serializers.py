from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.tokens import RefreshToken, TokenError

from .tokens import email_verification_token, get_user_from_uid

User = get_user_model()


class UserSerializer(serializers.ModelSerializer):
    """Public profile representation for the authenticated user."""

    full_name = serializers.ReadOnlyField()
    groups = serializers.SlugRelatedField(
        many=True,
        read_only=True,
        slug_field='name',
    )

    class Meta:
        model = User
        fields = (
            'id',
            'email',
            'first_name',
            'last_name',
            'full_name',
            'phone_number',
            'bio',
            'groups',
            'is_email_verified',
            'date_joined',
            'last_login',
            'updated_at',
        )
        read_only_fields = (
            'id',
            'email',
            'full_name',
            'groups',
            'is_email_verified',
            'date_joined',
            'last_login',
            'updated_at',
        )


class RegisterSerializer(serializers.ModelSerializer):
    """Register a new user account with password validation and confirmation."""

    password = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'},
    )
    password_confirm = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'},
    )

    class Meta:
        model = User
        fields = (
            'email',
            'first_name',
            'last_name',
            'phone_number',
            'password',
            'password_confirm',
        )

    def validate_email(self, value):
        email = value.strip().lower()
        if User.objects.filter(email=email).exists():
            raise serializers.ValidationError('A user with this email already exists.')
        return email

    def validate(self, attrs):
        if attrs['password'] != attrs['password_confirm']:
            raise serializers.ValidationError(
                {'password_confirm': 'Passwords do not match.'}
            )
        user_preview = User(
            email=attrs.get('email', ''),
            first_name=attrs.get('first_name', ''),
            last_name=attrs.get('last_name', ''),
        )
        validate_password(attrs['password'], user=user_preview)
        return attrs

    def create(self, validated_data):
        validated_data.pop('password_confirm')
        password = validated_data.pop('password')
        return User.objects.create_user(password=password, **validated_data)


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    """JWT login serializer that normalizes email and includes user details."""

    def validate(self, attrs):
        if 'email' in attrs and isinstance(attrs['email'], str):
            attrs['email'] = attrs['email'].strip().lower()
        data = super().validate(attrs)
        data['user'] = UserSerializer(self.user).data
        return data


class LogoutSerializer(serializers.Serializer):
    """Blacklist a refresh token on logout."""

    refresh = serializers.CharField(required=True)

    def save(self, **kwargs):
        try:
            token = RefreshToken(self.validated_data['refresh'])
            token.blacklist()
        except TokenError:
            raise serializers.ValidationError(
                {'refresh': 'Invalid or expired refresh token.'}
            )


class ChangePasswordSerializer(serializers.Serializer):
    """Change the password of an authenticated user."""

    old_password = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'},
    )
    new_password = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'},
    )
    new_password_confirm = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'},
    )

    def validate_old_password(self, value):
        user = self.context['request'].user
        if not user.check_password(value):
            raise serializers.ValidationError('Current password is incorrect.')
        return value

    def validate(self, attrs):
        if attrs['new_password'] != attrs['new_password_confirm']:
            raise serializers.ValidationError(
                {'new_password_confirm': 'New passwords do not match.'}
            )
        if attrs['old_password'] == attrs['new_password']:
            raise serializers.ValidationError(
                {'new_password': 'New password must be different from the current password.'}
            )
        validate_password(attrs['new_password'], user=self.context['request'].user)
        return attrs

    def save(self, **kwargs):
        user = self.context['request'].user
        user.set_password(self.validated_data['new_password'])
        user.save(update_fields=['password', 'updated_at'])
        return user


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True)

    def validate_email(self, value):
        return value.strip().lower()


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField(required=True)
    token = serializers.CharField(required=True)
    new_password = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'},
    )
    new_password_confirm = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'},
    )

    def validate(self, attrs):
        if attrs['new_password'] != attrs['new_password_confirm']:
            raise serializers.ValidationError(
                {'new_password_confirm': 'Passwords do not match.'}
            )

        user = get_user_from_uid(attrs['uid'])
        if user is None or not user.is_active:
            raise serializers.ValidationError({'uid': 'Invalid password reset link.'})

        if not default_token_generator.check_token(user, attrs['token']):
            raise serializers.ValidationError(
                {'token': 'Invalid or expired password reset token.'}
            )

        validate_password(attrs['new_password'], user=user)
        attrs['user'] = user
        return attrs

    def save(self, **kwargs):
        user = self.validated_data['user']
        user.set_password(self.validated_data['new_password'])
        user.save(update_fields=['password', 'updated_at'])
        return user


class EmailVerificationConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField(required=True)
    token = serializers.CharField(required=True)

    def validate(self, attrs):
        user = get_user_from_uid(attrs['uid'])
        if user is None:
            raise serializers.ValidationError({'uid': 'Invalid verification link.'})

        if user.is_email_verified:
            attrs['user'] = user
            attrs['already_verified'] = True
            return attrs

        if not email_verification_token.check_token(user, attrs['token']):
            raise serializers.ValidationError(
                {'token': 'Invalid or expired verification token.'}
            )

        attrs['user'] = user
        attrs['already_verified'] = False
        return attrs

    def save(self, **kwargs):
        user = self.validated_data['user']
        if not self.validated_data['already_verified']:
            user.is_email_verified = True
            user.save(update_fields=['is_email_verified', 'updated_at'])
        return user


class ResendVerificationSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True)

    def validate_email(self, value):
        return value.strip().lower()


class DeleteAccountSerializer(serializers.Serializer):
    password = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'},
    )

    def validate_password(self, value):
        user = self.context['request'].user
        if not user.check_password(value):
            raise serializers.ValidationError('Password is incorrect.')
        return value


class GoogleSocialLoginSerializer(serializers.Serializer):
    id_token = serializers.CharField(required=True, trim_whitespace=True)


class GitHubSocialLoginSerializer(serializers.Serializer):
    code = serializers.CharField(required=True, trim_whitespace=True)
    redirect_uri = serializers.URLField(required=False, allow_blank=True)


class UserGroupsUpdateSerializer(serializers.Serializer):
    """Validate a list of Django Group names for admin assignment."""

    groups = serializers.ListField(
        child=serializers.CharField(trim_whitespace=True, max_length=150),
        allow_empty=True,
        required=True,
    )

    def validate_groups(self, value):
        unique_names = list(dict.fromkeys(value))
        found_groups = list(Group.objects.filter(name__in=unique_names))
        found_names = {group.name for group in found_groups}
        missing = [name for name in unique_names if name not in found_names]
        if missing:
            raise serializers.ValidationError(
                f'Unknown group(s): {", ".join(missing)}.'
            )
        return found_groups
