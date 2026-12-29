from apps.trips.services.customer_language import details_with_language, booking_language

from rest_framework import serializers
from ..models import Trip , StopPoint
from utils.common import is_past_datetime , get_route_with_distance  , reverse_geocode
from utils.calculate_cost import calculate_total_cost
from django.utils.translation import gettext as _
from .stop_points import StopPointSerializer
from .airport import AirportSerializer
from .guest_driver_car import GuestDriverCarSerializer
from apps.vehicle.serializers import VehicleSerializer
from apps.earnings.services.commission_resolver import CommissionResolver
from django.utils import timezone
from datetime import datetime, timedelta, date, time, timezone as datetime_timezone
from decimal import Decimal
import re


def _format_snapshot_phone(country_code, phone):
    dial_code_match = re.search(r"\+\d+", country_code or "")
    dial_code = dial_code_match.group(0) if dial_code_match else (country_code or "").strip()
    phone_number = (phone or "").strip()
    return " ".join(part for part in [dial_code, phone_number] if part)


class TripSerializer(serializers.ModelSerializer):
    stop_points = StopPointSerializer(many=True, required=False, write_only=True)

    class Meta:
        model = Trip
        fields = '__all__'
        read_only_fields = [
            'id', 'status', 'created_at', 'started_at', 'completed_at', 'cost', 'route_polyline', 'is_paid',
            'stripe_payment_intent', 'expected_trip_duration_minutes', 'distance_miles', 
            'passenger', 'base_driver', 'office',
            'cancelled_by_driver', 'cancellation_reason', 'cancelled_at'  # Read-only cancellation fields
        ]
        extra_kwargs = {
            'car_type': {'required': False, 'allow_null': True},
            'cost': {'required': False},  # Cost is calculated, not provided
            'is_guest_driver': {'required': False},
            'guest_driver_name': {'required': False, 'allow_blank': True, 'allow_null': True},
            'guest_driver_phone': {'required': False, 'allow_blank': True, 'allow_null': True},
            'guest_driver_company': {'required': False, 'allow_blank': True, 'allow_null': True},
        }

    def create(self, validated_data):
        request = self.context.get('request')
        locale = self.context.get('locale', 'en')
        stop_points = validated_data.pop('stop_points', [])

        # Only validate if we're actually creating a trip (not just calculating cost)
        if request and hasattr(request, 'user') and request.user.is_authenticated:
            self._validate_trip_datetime(validated_data, request)
            self._validate_passenger_count(validated_data)
            validated_data['passenger'] = request.user.passenger_profile
        else:
            # For cost calculation, skip passenger validation
            # car_type is optional for cost calculation
            pass

        validated_data['route_polyline'], validated_data['cost'] = self._process_trip_data(validated_data, stop_points)
        self._enrich_address_info(validated_data, locale)

        validated_data['booking_details'] = details_with_language(
            validated_data.get('booking_details'), locale
        )
        trip = super().create(validated_data)
        self._create_stop_points(trip, stop_points)
        return trip

    def update(self, instance, validated_data):
        # Staff edits must not reset the customer's saved language.
        if 'booking_details' in validated_data:
            validated_data['booking_details'] = details_with_language(
                validated_data['booking_details'], booking_language(instance)
            )
        return super().update(instance, validated_data)

    def _validate_trip_datetime(self, data, request):
        trip_date = data.get("trip_date")
        trip_time = data.get("trip_time")
        if is_past_datetime(
            date_str=trip_date.strftime("%Y-%m-%d"),
            time_str=trip_time.strftime("%H:%M"),
            request=request
        ):
            raise serializers.ValidationError({"details": _("Time and date in the past")})

    def _validate_passenger_count(self, data):
        car_type = data.get('car_type')
        passengers_count = data.get('passengers_count')
        if not car_type:
            raise serializers.ValidationError({"details": _("You must choose the type of vehicle.")})
        if passengers_count and passengers_count > car_type.max_passengers_count:
            raise serializers.ValidationError({
                'passengers_count': _(
                    f"Passengers count ({passengers_count}) exceeds max capacity for car type '{car_type.name_en}' ({car_type.max_passengers_count})."
                )
            })

    def _process_trip_data(self, data, stop_points):
        result = get_route_with_distance(
            pickup_lat=data['pickup_lat'],
            pickup_lng=data['pickup_lng'],
            dropoff_lat=data['dropoff_lat'],
            dropoff_lng=data['dropoff_lng'],
            stop_points=stop_points
        )
        data['distance_miles'] = result['distance_miles']
        data['expected_trip_duration_minutes'] = result['duration_minutes']
        
        # For cost calculation, car_type might not be provided
        # Return a default cost of 0 if car_type is missing
        trip_time = data['trip_time']
        trip_date = data.get('trip_date')
        car_type = data.get('car_type')
        if car_type:
            total_cost, *_ = calculate_total_cost(
                trip_time,
                car_type.code,
                result['distance_miles'],
                pickup_lat=data['pickup_lat'],
                pickup_lng=data['pickup_lng'],
                dropoff_lat=data['dropoff_lat'],
                dropoff_lng=data['dropoff_lng'],
                manual_airport_id=data.get('airport'),
                trip_date=trip_date,
            )
        else:
            # If no car_type, return 0 cost (will be calculated separately in view)
            total_cost = 0

        return result['route_polyline'], total_cost

    def _enrich_address_info(self, data, locale):
        direction = data.get('airport_direction')
        if direction == 'from':
            coords = (data['dropoff_lat'], data['dropoff_lng'])
            prefix = 'dropoff'
        elif direction == 'to':
            coords = (data['pickup_lat'], data['pickup_lng'])
            prefix = 'pickup'
        else:
            return

        address_data = reverse_geocode(*coords, locale)
        if address_data:
            data[f'{prefix}_str'] = address_data['formatted_address']
            data[f'{prefix}_postal_code'] = address_data['postal_code']
            data[f'{prefix}_place_id'] = address_data['place_id']

    def _create_stop_points(self, trip, stop_points):
        for stop in stop_points:
            StopPoint.objects.create(trip=trip, **stop)

    # inside TripSerializer.validate  (or view if you prefer)
    def validate(self, attrs):
        passengers = attrs.get('passengers_count', 0)
        large      = attrs.get('large_suitcase', 0)
        small      = attrs.get('small_suitcase', 0)
        suitcases  = large + small
        
        if passengers > 7:
            raise serializers.ValidationError({
                "details": _(
                    "Our online pricing supports up to 7 passengers. "
                    "You selected %(count)s passengers, so please contact us directly at "
                    "07464 940 000 to complete your booking."
                ) % {"count": passengers},
            })

        if suitcases > 9:
            raise serializers.ValidationError({
                "details": _(
                    "We're sorry, but online bookings support a maximum of 9 suitcases in total. "
                    "You selected %(large)s large + %(small)s small = %(total)s suitcases, "
                    "so please contact us directly at 07464 940 000 to complete your booking."
                ) % {"large": large, "small": small, "total": suitcases},
            })

        # Validate 3-hour advance online-booking requirement
        trip_date = attrs.get('trip_date')
        trip_time = attrs.get('trip_time')
        
        if trip_date and trip_time:
            try:
                # Ensure they are date and time objects (DRF should convert them, but handle both cases)
                if isinstance(trip_date, str):
                    from django.utils.dateparse import parse_date
                    trip_date = parse_date(trip_date)
                if isinstance(trip_time, str):
                    from django.utils.dateparse import parse_time
                    trip_time = parse_time(trip_time)
                
                # Only validate if we have valid date and time objects
                if trip_date and trip_time and isinstance(trip_date, date) and isinstance(trip_time, time):
                    departure = timezone.make_aware(
                        datetime.combine(trip_date, trip_time),
                        timezone.get_current_timezone(),
                    )
                    now = timezone.now()
                    gap = departure - now

                    if gap < timedelta(hours=3):
                        hours, remainder = divmod(int(gap.total_seconds()), 3600)
                        minutes = remainder // 60
                        raise serializers.ValidationError({
                            "details": _(
                                "We're sorry, but online bookings must be made at least 3 hours in advance. "
                                "To arrange a trip within 3 hours, please contact us directly at 07464 940 000."
                            ),
                        })
            except (ValueError, TypeError, AttributeError) as e:
                # If date/time parsing or conversion fails, let DRF handle the field validation error
                # Don't raise here - let field-level validation handle it
                pass
            except serializers.ValidationError:
                # Re-raise ValidationError
                raise
            except Exception as e:
                # Convert any other exception to ValidationError to prevent 500 errors
                raise serializers.ValidationError({
                    "details": _("Error validating trip date and time. Please check your input.")
                })

        return attrs


class DriverTripProjection:
    """Explicit driver wire contract. Never inherit new financial model fields."""
    driver_keys = frozenset("""
        id status created_at started_at completed_at trip_date trip_time
        pickup_str pickup_lat pickup_lng dropoff_str dropoff_lat dropoff_lng
        route_polyline expected_trip_duration_minutes distance_miles
        passengers_count large_suitcase small_suitcase passenger passenger_info
        car_type stop_points journey_report
    """.split())

    def to_representation(self, obj):
        ctx = self.context
        if not (ctx.get("for_driver") or ctx.get("account_type") == "normal_driver"):
            return super().to_representation(obj)
        data = super().to_representation(obj)
        result = {k: v for k, v in data.items() if k in self.driver_keys}
        car = result.get("car_type")
        if isinstance(car, dict):
            result["car_type"] = {k: car[k] for k in (
                "id", "code", "name_en", "name_ar", "desc_en", "desc_ar",
                "icon", "max_passengers_count", "order") if k in car}
        driver = ctx.get("base_driver") or getattr(
            getattr(ctx.get("request"), "user", None), "base_driver", None)
        amount = None
        if driver and obj.base_driver_id in (None, driver.pk):
            if obj.status == "completed" and obj.base_driver_id == driver.pk:
                ledger = getattr(obj, "driver_earning", None)
                if ledger and ledger.driver_id == driver.pk:
                    amount = format(ledger.net_amount, ".2f")
            elif obj.status in ("pending", "accepted", "driver_on_the_way", "active"):
                if ctx.get("for_driver"):
                    amount = data.get("driver_earnings")
                elif obj.cost is not None:
                    rule = CommissionResolver.get_commission_rule(
                        vehicle_type=obj.car_type, driver=driver)
                    amount = format(obj.cost * rule.driver_percentage / Decimal("100"), ".2f")
        result["driver_earnings"] = amount
        return result


class TripWithStopPointBasicSerializer(DriverTripProjection, serializers.ModelSerializer):
    stop_points = StopPointSerializer(many=True, read_only=True)
    airport_info = AirportSerializer(source='airport', read_only=True)
    # Override passenger and car_type to return full objects instead of IDs
    passenger = serializers.SerializerMethodField()
    car_type = serializers.SerializerMethodField()
    cancelled_by_driver = serializers.SerializerMethodField()
    # When context['for_driver'] is true: estimate driver share using CommissionResolver + base_driver
    driver_earnings = serializers.SerializerMethodField()
    driver_commission_percentage = serializers.SerializerMethodField()

    class Meta:
        model = Trip
        fields = '__all__'

    def _base_driver_for_commission(self):
        ctx = self.context or {}
        driver = ctx.get('base_driver')
        if driver is not None:
            return driver
        request = ctx.get('request')
        if request and getattr(request, 'user', None) and request.user.is_authenticated:
            return getattr(request.user, 'base_driver', None)
        return None

    def get_driver_earnings(self, obj):
        if not (self.context or {}).get('for_driver'):
            return None
        driver = self._base_driver_for_commission()
        if driver is None or obj.cost is None:
            return None

        rule = CommissionResolver.get_commission_rule(
            vehicle_type=obj.car_type,
            driver=driver,
        )
        share = (
            Decimal(str(obj.cost))
            * (rule.driver_percentage / Decimal('100'))
        ).quantize(Decimal('0.01'))
        return str(share)

    def get_driver_commission_percentage(self, obj):
        if not (self.context or {}).get('for_driver'):
            return None
        driver = self._base_driver_for_commission()
        if driver is None:
            return None

        rule = CommissionResolver.get_commission_rule(
            vehicle_type=obj.car_type,
            driver=driver,
        )
        return float(rule.driver_percentage)

    def get_passenger(self, obj):
        """Return passenger full information instead of just ID"""
        user = getattr(obj.passenger, 'user', None) if obj.passenger else None
        if user:
            return {
                "first_name": user.first_name,
                "last_name": user.last_name,
                "phone_number": user.phone_number,
            }

        if obj.passenger_name or obj.passenger_email or obj.passenger_phone:
            name = (obj.passenger_name or "").strip()
            first_name, _, last_name = name.partition(" ")
            phone = _format_snapshot_phone(obj.passenger_country_code, obj.passenger_phone)
            return {
                "first_name": first_name or "Guest",
                "last_name": last_name,
                "phone_number": phone or obj.passenger_phone or "",
                "email": obj.passenger_email or "",
                "is_guest_checkout": bool(obj.is_guest_checkout),
            }

        return None
    
    def get_car_type(self, obj):
        """Return car_type full information instead of just ID"""
        if not obj.car_type:
            return None
        
        from apps.vehicle.serializers import VehicleTypeSerializer
        return VehicleTypeSerializer(obj.car_type).data
    
    def get_cancelled_by_driver(self, obj):
        """Return full driver information who cancelled the trip, or None"""
        if not obj.cancelled_by_driver_id:
            return None
        
        driver = obj.cancelled_by_driver_id
        user = getattr(driver, 'user', None)
        if not user:
            return None
        
        return {
            "id": driver.id,
            "user": {
                "id": user.id,
                "first_name": user.first_name,
                "last_name": user.last_name,
                "email": user.email,
                "phone_number": user.phone_number
            }
        }


class TripWithStopPointSerializer(DriverTripProjection, serializers.ModelSerializer):
    stop_points = StopPointSerializer(many=True, read_only=True)

    airport_info = AirportSerializer(source='airport', read_only=True)
    passenger_info = serializers.SerializerMethodField()
    driver_info = serializers.SerializerMethodField()
    vehicle_info = serializers.SerializerMethodField()
    cancelled_by_driver = serializers.SerializerMethodField()

    class Meta:
        model = Trip
        fields = '__all__'
        extra_fields = ['airport_info', 'passenger_info', 'driver_info', 'vehicle_info', 'cancelled_by_driver']

    def get_account_type(self):
        return self.context.get("account_type")

    def get_passenger_info(self, obj):
        if self.get_account_type() != 'normal_driver':
            return None
        user = getattr(obj.passenger, 'user', None)
        if user:
            return {
                "first_name": user.first_name,
                "last_name": user.last_name
            }
        if obj.passenger_name or obj.passenger_email or obj.passenger_phone:
            name = (obj.passenger_name or "").strip()
            first_name, _, last_name = name.partition(" ")
            return {
                "first_name": first_name or "Guest",
                "last_name": last_name,
                "email": obj.passenger_email or "",
                "phone_number": _format_snapshot_phone(
                    obj.passenger_country_code,
                    obj.passenger_phone,
                ) or obj.passenger_phone or "",
                "is_guest_checkout": bool(obj.is_guest_checkout),
            }
        return None

    def get_driver_info(self, obj):
        if self.get_account_type() != 'passenger':
            return None
        if getattr(obj, 'is_guest_driver', False):
            name = (obj.guest_driver_name or '').strip()
            if name:
                parts = name.split(None, 1)
                first_name = parts[0]
                last_name = parts[1] if len(parts) > 1 else ''
            else:
                first_name, last_name = 'Guest', 'Driver'
            return {
                'first_name': first_name,
                'last_name': last_name,
                'phone_number': obj.guest_driver_phone or '',
                'company': obj.guest_driver_company or '',
                'is_guest_driver': True,
            }
        user = getattr(obj.base_driver, 'user', None) if obj.base_driver_id else None
        if user:
            return {
                'first_name': user.first_name,
                'last_name': user.last_name,
                'phone_number' : user.phone_number,
                'is_guest_driver': False,
            }
        return None

    def get_vehicle_info(self, obj):
        if self.get_account_type() != 'passenger':
            return None
        if getattr(obj, 'is_guest_driver', False) and obj.guest_driver_car_id and obj.guest_driver_car:
            return GuestDriverCarSerializer(obj.guest_driver_car).data
        if not obj.base_driver_id:
            return None
        try:
            vehicle = obj.base_driver.normal_driver.vehicle
            return VehicleSerializer(vehicle).data if vehicle else None
        except AttributeError:
            return None

    def get_cancelled_by_driver(self, obj):
        """Return full driver information who cancelled the trip, or None"""
        if not obj.cancelled_by_driver_id:
            return None
        
        driver = obj.cancelled_by_driver_id
        user = getattr(driver, 'user', None)
        if not user:
            return None
        
        return {
            "id": driver.id,
            "user": {
                "id": user.id,
                "first_name": user.first_name,
                "last_name": user.last_name,
                "email": user.email,
                "phone_number": user.phone_number
            }
        }


class DriverTripDetailSerializer(TripWithStopPointSerializer):
    """Completed-journey report on the existing owner-authorised detail API."""

    journey_report = serializers.SerializerMethodField()

    def get_journey_report(self, obj):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        driver = getattr(user, "base_driver", None) if user and user.is_authenticated else None
        if obj.status != "completed" or driver is None or obj.base_driver_id != driver.pk:
            return None

        started, completed = obj.started_at, obj.completed_at
        duration = None
        if started is None and completed is None:
            timing_status = "not_recorded"
        elif started is None or completed is None:
            timing_status = "partial"
        elif completed < started:
            timing_status = "invalid_order"
        else:
            timing_status = "recorded"
            duration = int((completed - started).total_seconds())

        timestamp = serializers.DateTimeField(
            format="iso-8601", default_timezone=datetime_timezone.utc,
        )
        ledger = getattr(obj, "driver_earning", None)
        earnings = None
        # A reassignment must not reveal another driver's persisted earnings.
        if ledger is not None and ledger.driver_id == driver.pk:
            earnings = {
                "amount": format(ledger.net_amount, ".2f"),
                "currency": ledger.currency,
                "status": ledger.status,
                "recorded_at": timestamp.to_representation(ledger.created_at),
            }
        vehicle = obj.car_type
        return {
            "schema_version": 1,
            "trip_id": obj.pk,
            "reference": str(obj.pk),
            "status": obj.status,
            "scheduled_pickup": {
                "date": obj.trip_date.isoformat(),
                "time": obj.trip_time.isoformat(),
            },
            "pickup_address": obj.pickup_str,
            "dropoff_address": obj.dropoff_str,
            "vehicle_class": None if vehicle is None else {
                "id": vehicle.pk,
                "code": vehicle.code,
                "name_en": vehicle.name_en,
                "name_ar": vehicle.name_ar,
            },
            "started_at": timestamp.to_representation(started) if started else None,
            "completed_at": timestamp.to_representation(completed) if completed else None,
            "actual_duration_seconds": duration,
            "timing_status": timing_status,
            "driver_earnings": earnings,
        }






