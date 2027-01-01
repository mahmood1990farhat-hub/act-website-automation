"""Synthetic fare contracts. No project startup, database, email or provider calls."""
import ast
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock

from .test_customer_language import BASE, DOCUMENT_LOCALES, details_with_language, email_functions, sample
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_time
from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response


def load_definitions(module, env, names=None):
    # Same offline loading convention as the customer document tests.
    file = BASE / "apps/trips" / module
    tree = ast.parse(file.read_text())
    tree.body = [node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.ClassDef))
                 and (names is None or node.name in names)]
    exec(compile(tree, str(file), "exec"), env)


class PassengerFareTests(unittest.TestCase):
    PRIVATE = {"base_trip_cost", "transfer_fare", "min_adjustment", "regular_vat", "airport_vat"}
    VIEWS = ("InitiatePaymentView", "InitiateGuestPaymentView")

    def setUp(self):
        self.data = dict(car_type=1, passengers_count=1, trip_time="12:00", trip_date="2030-01-01",
                         passenger_name="Example", passenger_email="test@example.invalid",
                         passenger_country_code="+44", passenger_phone="0000")
        car = NS(id=1, code="STD", max_passengers_count=4, name_en="Test", name_ar="تجربة",
                 desc_en="", desc_ar="", icon=None)
        self.create = Mock(return_value=Mock(id=42))
        self.stripe = Mock()
        self.stripe.create.return_value = NS(id="pi_synthetic", client_secret="synthetic")
        self.route = Mock(return_value=dict(distance_miles=3.51, distance_meters=5650,
                                           duration_minutes=13, route_polyline="synthetic"))
        self.calculate = Mock(return_value=tuple(map(Decimal, ("18.53", "3.09", "0", "15.44", "0"))))
        self.env = dict(
            globals(), logger=Mock(), EMADBaseView=object, AllowAny=object, IsPassenger=object,
            IsVerifiedAndProfileCompleted=object, activate=Mock(), get_locale=lambda **kw: "en",
            remove_empty_values=dict, prepare_trip_data=lambda data, locale: data,
            get_route_with_distance=self.route, read_route_proof=Mock(return_value=None),
            VehicleType=NS(objects=NS(get=Mock(return_value=car), filter=Mock(return_value=[car]))),
            vehicle_accepts_luggage=lambda *args: True, luggage_patterns_for_vehicle=lambda *args: [(1, 2)],
            calculate_total_cost=self.calculate,
            apply_meet_and_greet_pricing=lambda total_cost, **kw: dict(
                total_cost=total_cost, available=False, meet_and_greet_fee=0, meet_and_greet_total=0,
                meet_and_greet_available_fee=0),
            persist_authoritative_meet_and_greet=lambda details, extra: details,
            PendingPayment=NS(objects=NS(create=self.create)), stripe=NS(PaymentIntent=self.stripe),
            get_bilingual_error_message=lambda en, ar, lang: en,
            TripSerializer=lambda data, **kw: NS(is_valid=lambda: True, validated_data=data),
        )
        load_definitions("views/initiate_payment.py", self.env)
        load_definitions("views/calculate_trip_cost.py", self.env)

    def post(self, name, **fields):
        request = NS(data={**self.data, **fields}, user=NS(passenger_profile=NS(id=1),
                     email=self.data["passenger_email"], first_name="Test", last_name="Passenger"))
        return self.env[name]().handle_post(request)

    def test_changed_and_invalid_quotes_have_no_side_effects(self):
        for view in self.VIEWS:
            for value in (1852, 1854, 0, -1, True, None, "1853", 1853.0):
                with self.subTest(view=view, amount=value):
                    response = self.post(view, quoted_total_pence=value)
                    self.assertEqual(response.status_code, 409)
                    self.assertEqual(response.data, {"success": False, "code": "quote_changed"})
        self.create.assert_not_called()
        self.assertEqual(self.stripe.mock_calls, [])

    def test_matching_and_legacy_payments_use_only_the_authoritative_amount(self):
        for view in self.VIEWS:
            for fields in ({}, {"quoted_total_pence": 1853}):
                with self.subTest(view=view, quoted=bool(fields)):
                    self.create.reset_mock()
                    self.stripe.reset_mock()
                    response = self.post(view, **fields)
                    self.assertEqual(response.status_code, 200)
                    self.create.assert_called_once()
                    self.stripe.create.assert_called_once()
                    stored = self.create.call_args.kwargs
                    self.assertNotIn("quoted_total_pence", stored["trip_data"])
                    self.assertLessEqual(self.PRIVATE, stored["price_breakdown"].keys())
                    self.assertEqual(stored["price_breakdown"]["regular_vat"], 3.09)
                    self.assertEqual(self.stripe.create.call_args.kwargs["amount"], 1853)
                    self.assertEqual(self.stripe.create.call_args.kwargs["currency"], "gbp")
                    self.assertEqual(response.data["price_breakdown"], {
                        "total_cost": 18.53, "airport_access_fee": 0,
                        "meet_and_greet_fee": 0, "meet_and_greet_total": 0,
                    })

    def test_quote_hides_private_fields_and_never_returns_tracebacks(self):
        result = self.post("CalculateTripCostView")
        self.assertEqual(result.status_code, 200)
        car = result.data["car_type"][0]
        self.assertTrue(self.PRIVATE.isdisjoint(car))
        self.assertNotIn("debug_vehicle_results", result.data)
        self.assertEqual(car["total_cost"], Decimal("18.53"))
        self.assertEqual(car["airport_access_fee"], 0)
        self.route.side_effect = RuntimeError("sensitive synthetic details")
        response = self.post("CalculateTripCostView")
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("sensitive", str(response.data))
        self.assertNotIn("RuntimeError", str(response.data))

    def test_airport_access_is_included_once(self):
        self.calculate.return_value = tuple(map(Decimal, ("28.53", "3.09", "10", "15.44", "0")))
        car = self.post("CalculateTripCostView").data["car_type"][0]
        self.assertEqual(car["airport_access_fee"], 10)
        self.assertTrue(self.PRIVATE.isdisjoint(car))
        summary = self.post(self.VIEWS[1], quoted_total_pence=2853).data["price_breakdown"]
        self.assertEqual(summary["airport_access_fee"], 10)
        self.assertEqual(summary["total_cost"], 28.53)
        self.assertEqual(self.stripe.create.call_args.kwargs["amount"], 2853)

    def test_passenger_history_does_not_change_admin_or_driver_projection(self):
        load_definitions("serializers/trip.py", self.env, {"PassengerFareFields"})
        hidden = self.PRIVATE | {"driver_commission_percentage", "driver_earnings", "price_breakdown",
                                 "stripe_payment_intent"}
        fields = hidden | {"id", "cost", "status"}

        class Model:
            def get_fields(self):
                return dict.fromkeys(fields)

        class Projection(self.env["PassengerFareFields"], Model):
            pass

        serializer = Projection()
        for role in ("admin", "normal_driver", "passenger"):
            serializer.context = {"account_type": role}
            self.assertEqual(set(serializer.get_fields()), fields - hidden if role == "passenger" else fields)

    def test_booking_emails_only_show_final_amount(self):
        for locale in ("en", "ar", *DOCUMENT_LOCALES):
            with self.subTest(locale=locale):
                trip = sample(locale)
                trip.cost, trip.base_trip_cost, trip.regular_vat = map(Decimal, ("18.53", "15.44", "3.09"))
                sent = []
                email_functions(sent)["send_passenger_confirmation"](trip.passenger.user, trip)
                self.assertEqual(len(sent), 1)
                self.assertIn("18.53", sent[0][1]["html_message"])
                self.assertNotRegex(str(sent), r"15\.44|3\.09|commercial uplift|regular_vat")

