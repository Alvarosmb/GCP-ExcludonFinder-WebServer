# rna_analysis/migrations/0005_add_started_at.py
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('rna_analysis', '0004_add_queue_system'),
    ]

    operations = [
        migrations.AddField(
            model_name='analysisjob',
            name='started_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='analysisjob',
            name='completed_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
