"""Driver incidents enter ACT's existing admin trip-complaint queue."""
from django.db import transaction
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsNormalDriver, IsVerifiedAndProfileCompleted
from apps.complaints.models import TripComplaint
from apps.trips.models import Trip


class DriverIncidentView(APIView):
    permission_classes = [IsAuthenticated, IsNormalDriver, IsVerifiedAndProfileCompleted]
    categories = {
        "traffic": "Traffic delay", "pickup": "Pickup or access issue",
        "no_show": "Passenger no-show", "breakdown": "Vehicle breakdown",
        "safety": "URGENT - Safety concern", "other": "Other issue",
    }

    @transaction.atomic
    def post(self, request, trip_id):
        category = request.data.get("category") if isinstance(request.data, dict) else None
        if not isinstance(category, str) or category not in self.categories:
            return Response({"detail": "Invalid category"}, status=400)
        if not request.user.is_active:
            return Response(status=403)
        trip = Trip.objects.select_for_update(of=("self",)).filter(
            pk=trip_id, base_driver__user=request.user, is_paid=True,
            status__in=("accepted", "driver_on_the_way", "active"),
        ).first()
        if not trip:
            return Response(status=404)
        title = "ACT driver - " + self.categories[category]
        # Serialise submissions on the assigned trip. A double tap or lost
        # response reuses this driver's open case for the same category.
        cases = TripComplaint.objects.filter(user=request.user, trip=trip,
            complaint_type="trip_issue", title=title)
        case = cases.filter(status__in=("pending", "under_review"), resolved=False).first()
        if case:
            return Response({"id": case.pk, "created": False})
        case = cases.create(user=request.user, trip=trip, complaint_type="trip_issue",
                            title=title, description="Driver reported " + self.categories[category])
        return Response({"id": case.pk, "created": True}, status=201)
