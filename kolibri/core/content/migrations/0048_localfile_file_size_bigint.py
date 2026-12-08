from django.db import migrations
from django.db import models


class Migration(migrations.Migration):
    dependencies = [
        ("content", "0047_file_included_presets"),
    ]

    operations = [
        migrations.AlterField(
            model_name="localfile",
            name="file_size",
            field=models.BigIntegerField(
                blank=True, null=True, db_column="file_size_bigint"
            ),
        ),
    ]
