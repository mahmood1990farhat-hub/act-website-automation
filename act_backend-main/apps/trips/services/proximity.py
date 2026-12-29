"""Straight-line proximity checks. No location history in the database."""
import json
import math
import os
from django.db import transaction
from django.utils import timezone
from apps.trips.models.trip import Trip, PickupApproach

HALF_MILE = 804.672


def enabled():
    return os.environ.get("ACT_VERIFIED_PROXIMITY") == "1"


def valid(value, low, high):
    return type(value) in (int, float) and low <= value <= high


def distance(a, b):
    lat, lng, end_lat, end_lng = map(math.radians, (*a, *b))
    h = (math.sin((end_lat-lat)/2)**2 +
         math.cos(lat)*math.cos(end_lat)*math.sin((end_lng-lng)/2)**2)
    return 12742000 * math.asin(math.sqrt(min(1, h)))


def eligible(samples, target, now, started=None):
    if not isinstance(samples, list) or len(samples) != 3:
        return False
    previous = None
    for sample in samples:
        if not isinstance(sample, list) or len(sample) != 5:
            return False
        lat, lng, accuracy, measured, received = sample
        if not (valid(lat, -90, 90) and valid(lng, -180, 180)
                and valid(accuracy, 0.01, 50) and valid(received, now-10, now)
                and valid(measured, now-10, received)
                and (started is None or measured >= started)):
            return False
        if distance((lat, lng), target) + accuracy > HALF_MILE:
            return False
        if previous:
            elapsed = measured - previous[3]
            if elapsed < 0.4 or received - previous[4] < 0.25:
                return False
            if distance(previous[:2], (lat, lng)) > 55*elapsed + accuracy + previous[2]:
                return False
        previous = sample
    return True


@transaction.atomic
def record_approach(trip_id, driver_id):
    trip = Trip.objects.select_for_update().filter(pk=trip_id,
        base_driver_id=driver_id, status="driver_on_the_way", is_paid=True).first()
    if trip:
        PickupApproach.objects.get_or_create(trip=trip)


def verified_exit(trip, connection):
    try:
        record = json.loads(connection.get(f"trip_tracking:{trip.pk}") or "{}")
        if not isinstance(record, dict) or record.get("driver_id") != trip.base_driver_id:
            return False
        if record.get("phase") != "active" or not trip.started_at:
            return False
        return eligible(record.get("fixes"), (trip.dropoff_lat, trip.dropoff_lng),
                        timezone.now().timestamp(), trip.started_at.timestamp())
    except (ValueError, TypeError, OverflowError):
        return False
