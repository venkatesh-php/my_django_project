from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail

from .tokens import email_verification_token, encode_uid


def send_verification_email(user):
    """Send an email verification link containing uid and token."""
    uid = encode_uid(user)
    token = email_verification_token.make_token(user)
    verify_url = f'{settings.FRONTEND_URL}/verify-email?uid={uid}&token={token}'

    subject = 'Verify your email address'
    message = (
        f'Hi {user.first_name or user.email},\n\n'
        f'Please verify your email address using the link below:\n'
        f'{verify_url}\n\n'
        f'For API testing (Postman), use:\n'
        f'  uid: {uid}\n'
        f'  token: {token}\n\n'
        f'If you did not create this account, you can ignore this email.'
    )

    send_mail(
        subject=subject,
        message=message,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
        fail_silently=False,
    )
    return uid, token


def send_password_reset_email(user):
    """Send a password reset link containing uid and token."""
    uid = encode_uid(user)
    token = default_token_generator.make_token(user)
    reset_url = f'{settings.FRONTEND_URL}/reset-password?uid={uid}&token={token}'

    subject = 'Reset your password'
    message = (
        f'Hi {user.first_name or user.email},\n\n'
        f'We received a request to reset your password. Use the link below:\n'
        f'{reset_url}\n\n'
        f'For API testing (Postman), use:\n'
        f'  uid: {uid}\n'
        f'  token: {token}\n\n'
        f'If you did not request a password reset, you can ignore this email.'
    )

    send_mail(
        subject=subject,
        message=message,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
        fail_silently=False,
    )
    return uid, token
