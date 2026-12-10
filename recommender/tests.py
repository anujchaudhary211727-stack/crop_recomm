from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


class LoginViewTests(TestCase):
    def test_legacy_account_can_login_with_username_email(self):
        user = User.objects.create_user(
            username="legacy@example.com",
            email="",
            password="secret123",
        )

        response = self.client.post(
            reverse("login"),
            {"email": "LEGACY@EXAMPLE.COM", "password": "secret123"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("predict"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.id)

    def test_login_by_email_field(self):
        user = User.objects.create_user(
            username="legacy-username",
            email="Person@Example.com",
            password="secret123",
        )

        response = self.client.post(
            reverse("login"),
            {"email": "person@example.com", "password": "secret123"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("predict"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.id)
