from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("trips", "0009_journey_timestamps")]
    operations = [
        migrations.CreateModel(name="PickupApproach", fields=[
            ("trip", models.OneToOneField(on_delete=models.CASCADE,
                primary_key=True, serialize=False, to="trips.trip")),
            ("observed_at", models.DateTimeField(auto_now_add=True)),
            ("delivery_status", models.CharField(default="held", max_length=20)),
        ])
    ]
