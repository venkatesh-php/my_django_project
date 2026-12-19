import re

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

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
