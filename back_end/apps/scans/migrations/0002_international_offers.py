from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("scans", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="reviewitem",
            name="source_region",
            field=models.CharField(blank=True, default="", max_length=10),
        ),
        migrations.CreateModel(
            name="InternationalOffer",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("region", models.CharField(max_length=2)),
                ("marketplace", models.CharField(max_length=200)),
                ("seller_name", models.CharField(max_length=300)),
                ("price", models.DecimalField(decimal_places=2, max_digits=14)),
                ("currency", models.CharField(max_length=3)),
                ("price_uzs", models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True)),
                ("url", models.URLField(max_length=1000)),
                ("product_title", models.CharField(blank=True, default="", max_length=500)),
                ("checked_at", models.DateTimeField(auto_now_add=True)),
                (
                    "scan",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="international_offers",
                        to="scans.scanrequest",
                    ),
                ),
            ],
            options={
                "ordering": ["region", "price"],
            },
        ),
    ]
