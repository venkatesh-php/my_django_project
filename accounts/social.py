import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework import status

from .models import SocialAccount

User = get_user_model()

GOOGLE_TOKENINFO_URL = 'https://oauth2.googleapis.com/tokeninfo'
GOOGLE_ISSUERS = ('https://accounts.google.com', 'accounts.google.com')
GITHUB_TOKEN_URL = 'https://github.com/login/oauth/access_token'
GITHUB_USER_URL = 'https://api.github.com/user'
GITHUB_EMAILS_URL = 'https://api.github.com/user/emails'
REQUEST_TIMEOUT_SECONDS = 15


class SocialAuthError(Exception):
    """Error raised during OAuth verification, exchange, or account linking."""

    def __init__(self, message, status_code=status.HTTP_400_BAD_REQUEST):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _http_json(url, method='GET', data=None, headers=None):
    req_headers = {'Accept': 'application/json'}
    if headers:
        req_headers.update(headers)

    encoded_data = None
    if data is not None:
        encoded_data = urlencode(data).encode('utf-8')
        req_headers.setdefault('Content-Type', 'application/x-www-form-urlencoded')

    request = Request(url, data=encoded_data, headers=req_headers, method=method)
    try:
        with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            body = response.read().decode('utf-8')
    except HTTPError as exc:
        raise SocialAuthError(
            'Unable to verify credentials with the social login provider.',
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc
    except URLError as exc:
        raise SocialAuthError(
            'Unable to reach the social login provider. Please try again.',
            status_code=status.HTTP_502_BAD_GATEWAY,
        ) from exc

    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise SocialAuthError(
            'Received an invalid response from the social login provider.',
            status_code=status.HTTP_502_BAD_GATEWAY,
        ) from exc


def _split_full_name(full_name):
    parts = (full_name or '').strip().split(None, 1)
    if not parts:
        return '', ''
    if len(parts) == 1:
        return parts[0][:150], ''
    return parts[0][:150], parts[1][:150]


def verify_google_id_token(id_token):
    """Verify a Google ID token and return a normalized social profile dict."""
    client_id = getattr(settings, 'GOOGLE_OAUTH_CLIENT_ID', '').strip()
    if not client_id:
        raise SocialAuthError(
            'Google login is not configured on the server.',
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    token_info = _http_json(
        f'{GOOGLE_TOKENINFO_URL}?{urlencode({"id_token": id_token})}'
    )

    if token_info.get('aud') != client_id:
        raise SocialAuthError(
            'Invalid Google token audience.',
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    if token_info.get('iss') not in GOOGLE_ISSUERS:
        raise SocialAuthError(
            'Invalid Google token issuer.',
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    email_verified = token_info.get('email_verified')
    if email_verified not in (True, 'true', 'True'):
        raise SocialAuthError(
            'Your Google email address is not verified.',
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    provider_uid = str(token_info.get('sub') or '').strip()
    email = (token_info.get('email') or '').strip().lower()
    if not provider_uid or not email:
        raise SocialAuthError(
            'Google account did not return a valid email and user ID.',
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    first_name = (token_info.get('given_name') or '').strip()[:150]
    last_name = (token_info.get('family_name') or '').strip()[:150]
    if not first_name and token_info.get('name'):
        first_name, last_name = _split_full_name(token_info.get('name'))

    return {
        'provider': SocialAccount.PROVIDER_GOOGLE,
        'provider_uid': provider_uid,
        'email': email,
        'first_name': first_name,
        'last_name': last_name,
    }


def exchange_github_code(code, redirect_uri=None):
    """Exchange a GitHub OAuth code for an access token and normalized profile."""
    client_id = getattr(settings, 'GITHUB_OAUTH_CLIENT_ID', '').strip()
    client_secret = getattr(settings, 'GITHUB_OAUTH_CLIENT_SECRET', '').strip()
    if not client_id or not client_secret:
        raise SocialAuthError(
            'GitHub login is not configured on the server.',
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    payload = {
        'client_id': client_id,
        'client_secret': client_secret,
        'code': code,
    }
    if redirect_uri:
        payload['redirect_uri'] = redirect_uri

    token_data = _http_json(
        GITHUB_TOKEN_URL,
        method='POST',
        data=payload,
    )
    access_token = token_data.get('access_token')
    if not access_token:
        error_msg = (
            token_data.get('error_description')
            or token_data.get('error')
            or 'GitHub did not return an access token.'
        )
        raise SocialAuthError(error_msg, status_code=status.HTTP_400_BAD_REQUEST)

    gh_headers = {
        'Authorization': f'Bearer {access_token}',
        'Accept': 'application/vnd.github+json',
        'User-Agent': 'Django-Auth-API',
    }
    profile = _http_json(GITHUB_USER_URL, headers=gh_headers)
    emails = _http_json(GITHUB_EMAILS_URL, headers=gh_headers)

    provider_uid = str(profile.get('id') or '').strip()
    if not provider_uid:
        raise SocialAuthError(
            'GitHub did not return a user ID.',
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    email = ''
    if isinstance(emails, list):
        primary = next(
            (
                entry
                for entry in emails
                if entry.get('primary') and entry.get('verified') and entry.get('email')
            ),
            None,
        )
        verified = primary or next(
            (
                entry
                for entry in emails
                if entry.get('verified') and entry.get('email')
            ),
            None,
        )
        if verified:
            email = verified['email'].strip().lower()

    if not email:
        raise SocialAuthError(
            'Your GitHub account does not have a verified email address.',
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    first_name, last_name = _split_full_name(profile.get('name') or profile.get('login'))
    return {
        'provider': SocialAccount.PROVIDER_GITHUB,
        'provider_uid': provider_uid,
        'email': email,
        'first_name': first_name,
        'last_name': last_name,
    }


@transaction.atomic
def get_or_create_social_user(profile):
    """Find or create a CustomUser linked to the given verified social profile."""
    provider = profile['provider']
    provider_uid = profile['provider_uid']
    email = profile['email'].strip().lower()

    social_account = (
        SocialAccount.objects.select_related('user')
        .filter(provider=provider, provider_uid=provider_uid)
        .first()
    )
    if social_account is not None:
        user = social_account.user
        if not user.is_active:
            raise SocialAuthError(
                'This account has been disabled.',
                status_code=status.HTTP_403_FORBIDDEN,
            )
        return user, False

    user = User.objects.filter(email=email).first()
    if user is not None:
        if not user.is_active:
            raise SocialAuthError(
                'This account has been disabled.',
                status_code=status.HTTP_403_FORBIDDEN,
            )
        updates = []
        if not user.is_email_verified:
            user.is_email_verified = True
            updates.append('is_email_verified')
        if not user.first_name and profile.get('first_name'):
            user.first_name = profile['first_name']
            updates.append('first_name')
        if not user.last_name and profile.get('last_name'):
            user.last_name = profile['last_name']
            updates.append('last_name')
        if updates:
            updates.append('updated_at')
            user.save(update_fields=updates)

        SocialAccount.objects.create(
            user=user,
            provider=provider,
            provider_uid=provider_uid,
        )
        return user, False

    user = User(
        email=email,
        first_name=profile.get('first_name', ''),
        last_name=profile.get('last_name', ''),
        is_email_verified=True,
        is_active=True,
    )
    user.set_unusable_password()
    user.save()

    SocialAccount.objects.create(
        user=user,
        provider=provider,
        provider_uid=provider_uid,
    )
    return user, True
