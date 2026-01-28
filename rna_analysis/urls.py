# rna_analysis/urls.py
from django.urls import path
from django.conf import settings
from django.conf.urls.static import static
from . import views

app_name = 'rna_analysis'

urlpatterns = [
    path('', views.submit_analysis, name='submit_analysis'),
    path('status/<int:job_id>/', views.job_status, name='job_status'),
    path('status/<int:job_id>/progress/', views.job_progress, name='job_progress'),
    path('getting-started/', views.getting_started, name='getting_started'),
    path('cli-tool/', views.cli_tool, name='cli_tool'),
    path('publications/', views.publications, name='publications'),
    path('check-example-files/', views.check_example_files, name='check_example_files'),
] + static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
