"""Only existing journey/detail views; no payment or external-service routes."""

from django.urls import path

from apps.trips.views.driver_trips import DriverTripDetailView
from apps.trips.views.end_trip import CompleteTripView
from apps.trips.views.start_trip import StartTripView


from apps.complaints.views.driver_incident import DriverIncidentView

from apps.accounts.views.auht_views import TokenRefreshView

urlpatterns = [
    path("api/auth/token/refresh/", TokenRefreshView.as_view()),
    path("api/complaints/driver/trips/<int:trip_id>/incident/", DriverIncidentView.as_view()),
    path("api/driver/trips/<int:trip_id>/", DriverTripDetailView.as_view()),
    path("api/trips/<int:trip_id>/start/", StartTripView.as_view()),
    path("api/trips/<int:trip_id>/complete/", CompleteTripView.as_view()),
]
