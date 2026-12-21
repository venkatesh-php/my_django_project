import re
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import mail
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .models import SocialAccount

User = get_user_model()


def _extract_uid_and_token(email_body):
    uid_match = re.search(r'uid:\s*(\S+)', email_body)
    token_match = re.search(r'token:\s*(\S+)', email_body)
    assert uid_match and token_match, f'Could not find uid/token in:\n{email_body}'
    return uid_match.group(1), token_match.group(1)


@override_settings(
    REST_FRAMEWORK={
        'DEFAULT_AUTHENTICATION_CLASSES': (
            'rest_framework_simplejwt.authentication.JWTAuthentication',
            'rest_framework.authentication.SessionAuthentication',
        ),
        'DEFAULT_PERMISSION_CLASSES': (
            'rest_framework.permissions.IsAuthenticated',
        ),
    }
)
class AuthAPITests(APITestCase):
    def setUp(self):
        cache.clear()
        self.register_url = reverse('accounts:register')
        self.login_url = reverse('accounts:login')
        self.logout_url = reverse('accounts:logout')
        self.refresh_url = reverse('accounts:token_refresh')
        self.verify_token_url = reverse('accounts:token_verify')
        self.profile_url = reverse('accounts:profile')
        self.change_password_url = reverse('accounts:change_password')
        self.reset_request_url = reverse('accounts:password_reset')
        self.reset_confirm_url = reverse('accounts:password_reset_confirm')
        self.verify_email_url = reverse('accounts:verify_email')
        self.resend_verification_url = reverse('accounts:resend_verification')
        self.delete_account_url = reverse('accounts:delete_account')

        self.password = 'Str0ng!Pass123'
        self.user_data = {
            'email': 'Alice@Example.com',
            'first_name': 'Alice',
            'last_name': 'Smith',
            'phone_number': '+15550100',
            'password': self.password,
            'password_confirm': self.password,
        }

    def _register_user(self):
        return self.client.post(self.register_url, self.user_data, format='json')

    def _auth_headers(self, access_token):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {access_token}')

    def test_register_creates_user_normalizes_email_and_sends_verification(self):
        res = self._register_user()
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertIn('access', res.data)
        self.assertIn('refresh', res.data)
        self.assertEqual(res.data['user']['email'], 'alice@example.com')
        self.assertFalse(res.data['user']['is_email_verified'])
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Verify your email', mail.outbox[0].subject)

    def test_register_duplicate_email_fails(self):
        self._register_user()
        res = self._register_user()
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('email', res.data)

    def test_register_password_mismatch_fails(self):
        bad = {**self.user_data, 'password_confirm': 'Different123!'}
        res = self.client.post(self.register_url, bad, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('password_confirm', res.data)

    def test_login_case_insensitive_email_and_invalid_credentials(self):
        self._register_user()

        res = self.client.post(
            self.login_url,
            {'email': 'ALICE@example.com', 'password': self.password},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn('access', res.data)
        self.assertIn('refresh', res.data)
        self.assertEqual(res.data['user']['email'], 'alice@example.com')

        bad = self.client.post(
            self.login_url,
            {'email': 'alice@example.com', 'password': 'WrongPassword!'},
            format='json',
        )
        self.assertEqual(bad.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_token_verify_refresh_rotation_and_logout_blacklist(self):
        reg = self._register_user()
        access = reg.data['access']
        refresh = reg.data['refresh']

        # Verify access token
        verify_res = self.client.post(
            self.verify_token_url, {'token': access}, format='json'
        )
        self.assertEqual(verify_res.status_code, status.HTTP_200_OK)

        # Refresh token rotates old refresh token
        refresh_res = self.client.post(
            self.refresh_url, {'refresh': refresh}, format='json'
        )
        self.assertEqual(refresh_res.status_code, status.HTTP_200_OK)
        new_access = refresh_res.data['access']
        new_refresh = refresh_res.data['refresh']

        # Old refresh token should now be blacklisted
        old_refresh_res = self.client.post(
            self.refresh_url, {'refresh': refresh}, format='json'
        )
        self.assertEqual(old_refresh_res.status_code, status.HTTP_401_UNAUTHORIZED)

        # Logout blacklists the new refresh token
        self._auth_headers(new_access)
        logout_res = self.client.post(
            self.logout_url, {'refresh': new_refresh}, format='json'
        )
        self.assertEqual(logout_res.status_code, status.HTTP_200_OK)

        after_logout = self.client.post(
            self.refresh_url, {'refresh': new_refresh}, format='json'
        )
        self.assertEqual(after_logout.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_profile_requires_auth_and_allows_update(self):
        unauth = self.client.get(self.profile_url)
        self.assertEqual(unauth.status_code, status.HTTP_401_UNAUTHORIZED)

        reg = self._register_user()
        self._auth_headers(reg.data['access'])

        get_res = self.client.get(self.profile_url)
        self.assertEqual(get_res.status_code, status.HTTP_200_OK)
        self.assertEqual(get_res.data['full_name'], 'Alice Smith')

        patch_res = self.client.patch(
            self.profile_url,
            {'first_name': 'Alicia', 'bio': 'React developer'},
            format='json',
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_res.data['first_name'], 'Alicia')
        self.assertEqual(patch_res.data['bio'], 'React developer')

    def test_change_password_revokes_old_refresh_tokens(self):
        reg = self._register_user()
        old_refresh = reg.data['refresh']
        self._auth_headers(reg.data['access'])

        new_password = 'NewStr0ng!Pass456'
        res = self.client.post(
            self.change_password_url,
            {
                'old_password': self.password,
                'new_password': new_password,
                'new_password_confirm': new_password,
            },
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn('access', res.data)
        self.assertIn('refresh', res.data)

        # Old refresh token is blacklisted
        old_refresh_res = self.client.post(
            self.refresh_url, {'refresh': old_refresh}, format='json'
        )
        self.assertEqual(old_refresh_res.status_code, status.HTTP_401_UNAUTHORIZED)

        # New password works for login
        login_res = self.client.post(
            self.login_url,
            {'email': 'alice@example.com', 'password': new_password},
            format='json',
        )
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)

    def test_email_verification_and_resend_flow(self):
        self._register_user()
        self.assertEqual(len(mail.outbox), 1)

        # Resend sends a second email
        resend_res = self.client.post(
            self.resend_verification_url,
            {'email': 'alice@example.com'},
            format='json',
        )
        self.assertEqual(resend_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 2)

        uid, token = _extract_uid_and_token(mail.outbox[-1].body)
        verify_res = self.client.post(
            self.verify_email_url,
            {'uid': uid, 'token': token},
            format='json',
        )
        self.assertEqual(verify_res.status_code, status.HTTP_200_OK)

        user = User.objects.get(email='alice@example.com')
        self.assertTrue(user.is_email_verified)

        # Calling verify again returns already verified safely
        repeat_res = self.client.post(
            self.verify_email_url,
            {'uid': uid, 'token': token},
            format='json',
        )
        self.assertEqual(repeat_res.status_code, status.HTTP_200_OK)
        self.assertIn('already verified', repeat_res.data['message'].lower())

    def test_password_reset_request_and_confirm_flow(self):
        reg = self._register_user()
        old_refresh = reg.data['refresh']
        mail.outbox.clear()

        # Unknown email returns identical 200 response without sending mail
        unknown_res = self.client.post(
            self.reset_request_url,
            {'email': 'nobody@example.com'},
            format='json',
        )
        self.assertEqual(unknown_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 0)

        # Known email sends reset email
        req_res = self.client.post(
            self.reset_request_url,
            {'email': 'alice@example.com'},
            format='json',
        )
        self.assertEqual(req_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 1)

        uid, token = _extract_uid_and_token(mail.outbox[0].body)
        new_password = 'ResetStr0ng!Pass789'
        confirm_res = self.client.post(
            self.reset_confirm_url,
            {
                'uid': uid,
                'token': token,
                'new_password': new_password,
                'new_password_confirm': new_password,
            },
            format='json',
        )
        self.assertEqual(confirm_res.status_code, status.HTTP_200_OK)

        # Old refresh token revoked
        old_refresh_res = self.client.post(
            self.refresh_url, {'refresh': old_refresh}, format='json'
        )
        self.assertEqual(old_refresh_res.status_code, status.HTTP_401_UNAUTHORIZED)

        # Login succeeds with new password
        login_res = self.client.post(
            self.login_url,
            {'email': 'alice@example.com', 'password': new_password},
            format='json',
        )
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)

    def test_delete_account_requires_valid_password(self):
        reg = self._register_user()
        self._auth_headers(reg.data['access'])

        wrong_res = self.client.delete(
            self.delete_account_url, {'password': 'WrongPassword!'}, format='json'
        )
        self.assertEqual(wrong_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(User.objects.filter(email='alice@example.com').exists())

        ok_res = self.client.delete(
            self.delete_account_url, {'password': self.password}, format='json'
        )
        self.assertEqual(ok_res.status_code, status.HTTP_200_OK)
        self.assertFalse(User.objects.filter(email='alice@example.com').exists())


@override_settings(
    GOOGLE_OAUTH_CLIENT_ID='test-google-client-id.apps.googleusercontent.com',
    GITHUB_OAUTH_CLIENT_ID='test-github-client-id',
    GITHUB_OAUTH_CLIENT_SECRET='test-github-client-secret',
    REST_FRAMEWORK={
        'DEFAULT_AUTHENTICATION_CLASSES': (
            'rest_framework_simplejwt.authentication.JWTAuthentication',
            'rest_framework.authentication.SessionAuthentication',
        ),
        'DEFAULT_PERMISSION_CLASSES': (
            'rest_framework.permissions.IsAuthenticated',
        ),
    },
)
class SocialAuthAPITests(APITestCase):
    def setUp(self):
        cache.clear()
        self.google_url = reverse('accounts:social_google')
        self.github_url = reverse('accounts:social_github')

    @patch('accounts.social._http_json')
    def test_google_login_creates_user_and_reuses_social_account(self, mock_http):
        mock_http.return_value = {
            'aud': 'test-google-client-id.apps.googleusercontent.com',
            'iss': 'https://accounts.google.com',
            'sub': 'google-uid-123',
            'email': 'Bob@Example.com',
            'email_verified': 'true',
            'given_name': 'Bob',
            'family_name': 'Jones',
        }

        res = self.client.post(self.google_url, {'id_token': 'fake-token'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertTrue(res.data['is_new_user'])
        self.assertIn('access', res.data)
        self.assertIn('refresh', res.data)
        self.assertEqual(res.data['user']['email'], 'bob@example.com')
        self.assertTrue(res.data['user']['is_email_verified'])

        user = User.objects.get(email='bob@example.com')
        self.assertFalse(user.has_usable_password())
        self.assertTrue(
            SocialAccount.objects.filter(
                user=user,
                provider=SocialAccount.PROVIDER_GOOGLE,
                provider_uid='google-uid-123',
            ).exists()
        )

        # Second login reuses existing SocialAccount
        res2 = self.client.post(self.google_url, {'id_token': 'fake-token'}, format='json')
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        self.assertFalse(res2.data['is_new_user'])
        self.assertEqual(User.objects.count(), 1)

    @patch('accounts.social._http_json')
    def test_google_login_auto_links_verified_email_to_local_account(self, mock_http):
        user = User.objects.create_user(
            email='alice@example.com',
            password='Str0ng!Pass123',
            is_email_verified=False,
        )
        mock_http.return_value = {
            'aud': 'test-google-client-id.apps.googleusercontent.com',
            'iss': 'accounts.google.com',
            'sub': 'google-uid-456',
            'email': 'alice@example.com',
            'email_verified': 'true',
            'given_name': 'Alice',
        }

        res = self.client.post(self.google_url, {'id_token': 'fake-token'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertFalse(res.data['is_new_user'])

        user.refresh_from_db()
        self.assertTrue(user.is_email_verified)
        self.assertEqual(user.first_name, 'Alice')
        self.assertTrue(user.has_usable_password())
        self.assertTrue(
            SocialAccount.objects.filter(
                user=user,
                provider=SocialAccount.PROVIDER_GOOGLE,
                provider_uid='google-uid-456',
            ).exists()
        )

    @patch('accounts.social._http_json')
    def test_google_login_rejects_unverified_email_and_bad_audience(self, mock_http):
        mock_http.return_value = {
            'aud': 'wrong-client-id',
            'iss': 'https://accounts.google.com',
            'sub': 'google-uid-789',
            'email': 'carol@example.com',
            'email_verified': 'true',
        }
        bad_aud = self.client.post(self.google_url, {'id_token': 't'}, format='json')
        self.assertEqual(bad_aud.status_code, status.HTTP_400_BAD_REQUEST)

        mock_http.return_value['aud'] = 'test-google-client-id.apps.googleusercontent.com'
        mock_http.return_value['email_verified'] = 'false'
        unverified = self.client.post(self.google_url, {'id_token': 't'}, format='json')
        self.assertEqual(unverified.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(User.objects.filter(email='carol@example.com').exists())

    @patch('accounts.social._http_json')
    def test_github_login_creates_user_with_primary_verified_email(self, mock_http):
        mock_http.side_effect = [
            {'access_token': 'gho_fake_token'},
            {'id': 998877, 'name': 'Grace Hopper'},
            [
                {'email': 'alt@example.com', 'primary': False, 'verified': True},
                {'email': 'grace@example.com', 'primary': True, 'verified': True},
            ],
        ]

        res = self.client.post(self.github_url, {'code': 'fake-code'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertTrue(res.data['is_new_user'])
        self.assertEqual(res.data['user']['email'], 'grace@example.com')
        self.assertEqual(res.data['user']['first_name'], 'Grace')
        self.assertEqual(res.data['user']['last_name'], 'Hopper')
        self.assertTrue(res.data['user']['is_email_verified'])

    @patch('accounts.social._http_json')
    def test_github_login_rejects_when_no_verified_email(self, mock_http):
        mock_http.side_effect = [
            {'access_token': 'gho_fake_token'},
            {'id': 112233, 'name': 'No Verified'},
            [{'email': 'unverified@example.com', 'primary': True, 'verified': False}],
        ]

        res = self.client.post(self.github_url, {'code': 'fake-code'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(User.objects.count(), 0)

    @patch('accounts.social._http_json')
    def test_social_login_rejects_disabled_user(self, mock_http):
        user = User.objects.create_user(
            email='disabled@example.com',
            password='Str0ng!Pass123',
            is_active=False,
        )
        SocialAccount.objects.create(
            user=user,
            provider=SocialAccount.PROVIDER_GOOGLE,
            provider_uid='google-disabled-1',
        )
        mock_http.return_value = {
            'aud': 'test-google-client-id.apps.googleusercontent.com',
            'iss': 'https://accounts.google.com',
            'sub': 'google-disabled-1',
            'email': 'disabled@example.com',
            'email_verified': 'true',
        }

        res = self.client.post(self.google_url, {'id_token': 't'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)


@override_settings(
    REST_FRAMEWORK={
        'DEFAULT_AUTHENTICATION_CLASSES': (
            'rest_framework_simplejwt.authentication.JWTAuthentication',
            'rest_framework.authentication.SessionAuthentication',
        ),
        'DEFAULT_PERMISSION_CLASSES': (
            'rest_framework.permissions.IsAuthenticated',
        ),
    },
)
class UserGroupsAPITests(APITestCase):
    def setUp(self):
        cache.clear()
        self.profile_url = reverse('accounts:profile')
        self.group_list_url = reverse('accounts:group_list')
        self.login_url = reverse('accounts:login')

        self.editor_group = Group.objects.create(name='editor')
        self.viewer_group = Group.objects.create(name='viewer')

        self.password = 'Str0ng!Pass123'
        self.user = User.objects.create_user(
            email='member@example.com',
            password=self.password,
        )
        self.admin = User.objects.create_superuser(
            email='admin@example.com',
            password=self.password,
        )
        self.user_groups_url = reverse(
            'accounts:user_groups', kwargs={'user_id': self.user.id}
        )

    def _authenticate(self, email):
        res = self.client.post(
            self.login_url,
            {'email': email, 'password': self.password},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")

    def test_profile_shows_groups_read_only(self):
        self.user.groups.add(self.viewer_group)
        self._authenticate(self.user.email)

        get_res = self.client.get(self.profile_url)
        self.assertEqual(get_res.status_code, status.HTTP_200_OK)
        self.assertEqual(get_res.data['groups'], ['viewer'])

        patch_res = self.client.patch(
            self.profile_url,
            {'groups': ['editor'], 'first_name': 'Member'},
            format='json',
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_res.data['first_name'], 'Member')
        self.assertEqual(
            list(self.user.groups.values_list('name', flat=True)),
            ['viewer'],
        )

    def test_regular_user_cannot_list_or_assign_groups(self):
        self._authenticate(self.user.email)

        list_res = self.client.get(self.group_list_url)
        self.assertEqual(list_res.status_code, status.HTTP_403_FORBIDDEN)

        get_res = self.client.get(self.user_groups_url)
        self.assertEqual(get_res.status_code, status.HTTP_403_FORBIDDEN)

        patch_res = self.client.patch(
            self.user_groups_url, {'groups': ['editor']}, format='json'
        )
        self.assertEqual(patch_res.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_can_list_assign_and_clear_user_groups(self):
        self._authenticate(self.admin.email)

        list_res = self.client.get(self.group_list_url)
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        self.assertEqual(list_res.data['groups'], ['editor', 'viewer'])

        patch_res = self.client.patch(
            self.user_groups_url,
            {'groups': ['editor', 'viewer', 'editor']},
            format='json',
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertCountEqual(patch_res.data['user']['groups'], ['editor', 'viewer'])

        get_res = self.client.get(self.user_groups_url)
        self.assertEqual(get_res.status_code, status.HTTP_200_OK)
        self.assertEqual(get_res.data['groups'], ['editor', 'viewer'])

        clear_res = self.client.put(
            self.user_groups_url, {'groups': []}, format='json'
        )
        self.assertEqual(clear_res.status_code, status.HTTP_200_OK)
        self.assertEqual(clear_res.data['user']['groups'], [])

    def test_admin_rejects_unknown_group_and_missing_user(self):
        self._authenticate(self.admin.email)

        bad_group = self.client.patch(
            self.user_groups_url, {'groups': ['editor', 'does-not-exist']}, format='json'
        )
        self.assertEqual(bad_group.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('groups', bad_group.data)

        missing_user_url = reverse('accounts:user_groups', kwargs={'user_id': 99999})
        missing_res = self.client.patch(
            missing_user_url, {'groups': ['editor']}, format='json'
        )
        self.assertEqual(missing_res.status_code, status.HTTP_404_NOT_FOUND)
