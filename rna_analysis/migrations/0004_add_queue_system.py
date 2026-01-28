# rna_analysis/migrations/0004_add_queue_system.py
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('rna_analysis', '0003_alter_analysisjob_options_analysisjob_error_message_and_more'),
    ]

    operations = [
        # Añadir solo los campos que faltan
        migrations.AddField(
            model_name='analysisjob',
            name='queue_position',
            field=models.IntegerField(blank=True, help_text='Position in the analysis queue', null=True),
        ),
        migrations.AddField(
            model_name='analysisjob',
            name='queued_at',
            field=models.DateTimeField(blank=True, help_text='When the job was added to the queue', null=True),
        ),
        migrations.AddField(
            model_name='analysisjob',
            name='updated_at',
            field=models.DateTimeField(auto_now=True, null=True),
        ),
        # Modificar el campo status para incluir el estado 'queued'
        migrations.AlterField(
            model_name='analysisjob',
            name='status',
            field=models.CharField(choices=[('queued', 'Queued'), ('running', 'Running'), ('completed', 'Completed'), ('failed', 'Failed')], default='queued', max_length=20),
        ),
        # Actualizar las opciones del modelo
        migrations.AlterModelOptions(
            name='analysisjob',
            options={'ordering': ['queued_at', '-created_at']},
        ),
        # Añadir los índices nuevos
        migrations.AddIndex(
            model_name='analysisjob',
            index=models.Index(fields=['queued_at'], name='rna_analysis_queued_at_idx'),
        ),
        migrations.AddIndex(
            model_name='analysisjob',
            index=models.Index(fields=['queue_position'], name='rna_analysis_queue_pos_idx'),
        ),
    ]
