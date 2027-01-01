"""Run with python -m apps.trips.tests.check_passenger_fare_pdf and WeasyPrint/pypdf."""
import os
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from pypdf import PdfReader
from weasyprint import HTML as WeasyHTML

from .test_customer_language import (
    sample, settings, booking_language, render_customer_document,
    format_booking_details_for_email, render_to_string,
)
from .test_passenger_fare_privacy import load_definitions


def no_requests(url, *args, **kwargs):
    raise ValueError("External resources disabled in fixture")


def HTML(*args, **kwargs):
    html = kwargs["string"]
    assert "18.53" in html
    for private in ("15.44", "3.09", "commercial uplift", "الزيادة التجارية"):
        assert private not in html.lower()
    return WeasyHTML(*args, url_fetcher=no_requests, **kwargs)


def main():
    env = dict(globals())
    load_definitions("services/pdf_generator.py", env)
    for locale in ("en", "ar"):
        trip = sample(locale)
        trip.cost, trip.base_trip_cost, trip.regular_vat = map(Decimal, ("18.53", "15.44", "3.09"))
        for kind in ("booking", "cancellation"):
            data = env[f"generate_{kind}_confirmation_pdf"](trip).getvalue()
            assert data.startswith(b"%PDF")
            pdf = PdfReader(BytesIO(data))
            assert 1 <= len(pdf.pages) <= 3
            text = "".join(page.extract_text() for page in pdf.pages)
            assert "18.53" in text and "15.44" not in text and "3.09" not in text, (locale, kind)
            print("PASS", locale, kind, "pages", len(pdf.pages))


if __name__ == "__main__":
    main()
