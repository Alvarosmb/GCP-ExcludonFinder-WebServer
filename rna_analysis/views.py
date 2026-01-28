# rna_analysis/views.py
from django.shortcuts import render, redirect
from django.http import JsonResponse
from django.conf import settings
from django.utils import timezone
from .forms import AnalysisJobForm
from .models import AnalysisJob
from .tasks import run_analysis_task
import os
import logging

logger = logging.getLogger(__name__)



def submit_analysis(request):
    if request.method == 'POST':
        logger.debug("Received files:")
        for name, file in request.FILES.items():
            logger.debug(f"{name}: {file.name} (type: {file.content_type})")
        
        logger.debug(f"POST data: {request.POST}")
        form = AnalysisJobForm(request.POST, request.FILES)
        logger.debug(f"Form errors: {form.errors}")

        if form.is_valid():
            try:
                job = form.save(commit=False)
                job.status = 'queued'
                job.queued_at = timezone.now()
                job.save()

                job.queue_position = AnalysisJob.objects.filter(status='queued').count()
                job.save()

                run_analysis_task.delay(job.id)

                return redirect('rna_analysis:job_status', job_id=job.id)
            except Exception as e:
                logger.error(f"Error submitting job: {str(e)}")
                form.add_error(None, f"Error submitting job: {str(e)}")
    else:
        form = AnalysisJobForm()

    queue_info = {
        'running_jobs': AnalysisJob.objects.filter(status='running').count(),
        'queued_jobs': AnalysisJob.objects.filter(status='queued').count(),
    }

    return render(request, 'rna_analysis/submit.html', {
        'form': form,
        'queue_info': queue_info
    })





def job_status(request, job_id):
    """Display job status with queue information"""
    try:
        job = AnalysisJob.objects.get(id=job_id)
        context = {'job': job}

        # Add queue information if job is queued
        if job.status == 'queued':
            running_jobs = AnalysisJob.objects.filter(status='running').count()
            jobs_ahead = AnalysisJob.objects.filter(
                status='queued',
                queued_at__lt=job.queued_at
            ).count()
            
            context.update({
                'queue_info': {
                    'position': job.queue_position,
                    'running_jobs': running_jobs,
                    'jobs_ahead': jobs_ahead,
                    # Rough estimate: 30 mins per job
                    'estimated_wait': (jobs_ahead + running_jobs) * 30
                }
            })
        
        elif job.status == 'completed':
            # Construct full filesystem paths
            result_dir = job.get_result_dir()
            convergent_path = job.get_convergent_path()
            divergent_path = job.get_divergent_path()

            # Log paths for debugging
            logger.debug(f"Looking for results in: {result_dir}")
            logger.debug(f"Convergent path: {convergent_path}")
            logger.debug(f"Divergent path: {divergent_path}")

            # Verify files exist
            if os.path.exists(convergent_path) and os.path.exists(divergent_path):
                # Construct URLs relative to MEDIA_URL
                media_prefix = settings.MEDIA_URL.rstrip('/')
                context['results'] = {
                    'convergent': f'{media_prefix}/results/{job.id}/Convergent_Excludons_{job.job_name}.csv',
                    'divergent': f'{media_prefix}/results/{job.id}/Divergent_Excludons_{job.job_name}.csv'
                }
                logger.debug(f"Result URLs: {context['results']}")
            else:
                logger.error(f"Results files not found for job {job_id}")
                if not os.path.exists(convergent_path):
                    logger.error(f"Missing convergent file: {convergent_path}")
                if not os.path.exists(divergent_path):
                    logger.error(f"Missing divergent file: {divergent_path}")
                context['error'] = "Result files not found. Please contact support."

        elif job.status == 'failed':
            logger.error(f"Analysis job {job_id} failed. Error message: {job.error_message}")
            context['error'] = job.error_message or "Analysis failed for unknown reason"

        return render(request, 'rna_analysis/status.html', context)

    except AnalysisJob.DoesNotExist:
        logger.error(f"Analysis job {job_id} not found")
        return render(request, 'rna_analysis/status.html', {
            'error': 'Analysis job not found. It may have been cleaned up due to inactivity.'
        })

def job_progress(request, job_id):
    """AJAX endpoint for checking job progress and queue status"""
    try:
        job = AnalysisJob.objects.get(id=job_id)
        
        response = {
            'status': job.status,
            'updated_at': job.updated_at.isoformat(),
        }

        # Add status-specific information
        if job.status == 'queued':
            # Update queue information
            running_jobs = AnalysisJob.objects.filter(status='running').count()
            jobs_ahead = AnalysisJob.objects.filter(
                status='queued',
                queued_at__lt=job.queued_at
            ).count()
            
            response.update({
                'queue_position': job.queue_position,
                'running_jobs': running_jobs,
                'jobs_ahead': jobs_ahead,
                'estimated_wait': (jobs_ahead + running_jobs) * 30  # 30 mins per job
            })
        
        elif job.status == 'running':
            # Add progress information
            response.update({
                'progress': job.progress,
                'progress_percentage': job.get_progress_percentage()
            })
        
        return JsonResponse(response)
    
    except AnalysisJob.DoesNotExist:
        return JsonResponse({
            'error': 'Job not found'
        }, status=404)
    
    except Exception as e:
        logger.error(f"Error checking job progress: {str(e)}")
        return JsonResponse({
            'error': str(e)
        }, status=500)

def getting_started(request):
    """Render the getting started page"""
    return render(request, 'rna_analysis/getting_started.html')

def cli_tool(request):
    """Render the CLI tool page"""
    return render(request, 'rna_analysis/cli_tool.html')

def publications(request):
    """Render the publications page"""
    return render(request, 'rna_analysis/publications.html')


# Al final de tu archivo views.py, añade esta función:

def check_example_files(request):
    """Debug endpoint to check example files availability"""
    example_files_dir = os.path.join(settings.STATIC_ROOT, 'rna_analysis', 'example_files')
    files_status = {}
    
    for filename in ['E.coli_K12_MG1655.fna', 'E.coli_K12_MG1655.gff', 'test_R1.fastq', 'test_R2.fastq']:
        file_path = os.path.join(example_files_dir, filename)
        files_status[filename] = {
            'exists': os.path.exists(file_path),
            'size': os.path.getsize(file_path) if os.path.exists(file_path) else 0,
            'readable': os.access(file_path, os.R_OK) if os.path.exists(file_path) else False,
            'path': file_path
        }
    
    return JsonResponse({
        'static_root': settings.STATIC_ROOT,
        'static_url': settings.STATIC_URL,
        'example_files_dir': example_files_dir,
        'files': files_status
    })
