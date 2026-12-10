from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


class PredictionViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="crop@example.com",
            email="crop@example.com",
            password="secret123",
        )
        self.client.login(username="crop@example.com", password="secret123")

    def test_prediction_saves_and_returns_200(self):
        response = self.client.post(
            reverse("predict"),
            {
                "N": "90",
                "P": "40",
                "K": "40",
                "temperature": "20",
                "humidity": "80",
                "ph": "7",
                "rainfall": "200",
                "soil_type": "loamy",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.user.predictions.count(), 1)

    def test_invalid_humidity_redirects_to_predict(self):
        response = self.client.post(
            reverse("predict"),
            {
                "N": "90",
                "P": "40",
                "K": "40",
                "temperature": "20",
                "humidity": "101",
                "ph": "7",
                "rainfall": "200",
                "soil_type": "loamy",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("predict"))
        self.assertEqual(self.user.predictions.count(), 0)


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
