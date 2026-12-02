# Generated manually for agent catalog (is_published + category)

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("agents", "0005_agent_organization"),
    ]

    operations = [
        migrations.AddField(
            model_name="agent",
            name="is_published",
            field=models.BooleanField(
                db_index=True,
                default=False,
                help_text="If true, listed in the public counterpart catalog for negotiations.",
            ),
        ),
        migrations.AddField(
            model_name="agent",
            name="category",
            field=models.CharField(
                blank=True,
                db_index=True,
                default="",
                help_text="Catalog category, e.g. subscription, travel, commerce.",
                max_length=50,
            ),
        ),
        migrations.AddIndex(
            model_name="agent",
            index=models.Index(
                fields=["is_published", "status"],
                name="idx_agent_published",
            ),
        ),
    ]
