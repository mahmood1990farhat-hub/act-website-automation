"""Renewable driver-app sessions. Ordinary account tokens retain global settings."""
from datetime import timedelta

from rest_framework_simplejwt.tokens import RefreshToken


class DriverAppRefresh(RefreshToken):
    lifetime = timedelta(days=7)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.token is None:
            self["act_driver_app"] = True


def driver_eligible(user):
    return (user.is_active and user.account_type == "normal_driver"
            and not user.is_staff and not user.is_superuser
            and getattr(user, "is_admin_verified", False))


def issue_driver_refresh(user):
    cls = DriverAppRefresh if driver_eligible(user) else RefreshToken
    return cls.for_user(user)
