import os
from celery import Celery

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'excludon_project.settings')

app = Celery('excludon_project')
app.config_from_object('django.conf:settings', namespace='CELERY')
app.autodiscover_tasks()

app.conf.task_routes = {
    'rna_analysis.tasks.run_analysis_task': {'queue': 'analysis'},
}

app.conf.task_default_queue = 'default'
