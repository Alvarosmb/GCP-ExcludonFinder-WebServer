# rna_analysis/tasks.py
from celery import shared_task
from datetime import datetime, timedelta
import os
import shutil
import subprocess
from django.conf import settings
from django.utils import timezone
from .models import AnalysisJob
import logging

logger = logging.getLogger(__name__)

def ensure_directory_exists(path):
    """Create directory if it doesn't exist"""
    try:
        if not os.path.exists(path):
            os.makedirs(path, mode=0o777, exist_ok=True)
            logger.info(f"Created directory: {path}")
            
            # Set full permissions recursively
            for root, dirs, files in os.walk(path):
                for d in dirs:
                    os.chmod(os.path.join(root, d), 0o777)
                for f in files:
                    os.chmod(os.path.join(root, f), 0o777)

    except Exception as e:
        logger.error(f"Error creating directory {path}: {str(e)}")
        raise



@shared_task(queue='analysis')
def run_analysis_task(job_id):
    """Run RNA analysis with queue management and improved error handling"""
    logger.info(f"Starting analysis task for job {job_id}")

    try:
        # Get the current job
        job = AnalysisJob.objects.get(id=job_id)

        # Check if there are any running jobs other than this one
        running_jobs = AnalysisJob.objects.filter(status='running').exclude(id=job_id).count()

        if running_jobs > 0:
            # Other jobs are running, ensure this job is properly queued
            logger.info(f"Other jobs running, queuing job {job_id}")
            job.move_to_queue()
            # Requeue the task to check again later
            run_analysis_task.apply_async(args=[job_id], countdown=60)
            return

        # No other running jobs, we can start this one
        logger.info(f"Starting analysis for job {job_id}")
        job.start_analysis()

        # Create necessary directories
        directories = [
            os.path.join(settings.MEDIA_ROOT, 'results', str(job_id)),
            os.path.join(settings.BASE_DIR, 'output', 'Excludons', job.job_name),
            os.path.join(settings.BASE_DIR, 'output', 'alignment'),
            os.path.join(settings.BASE_DIR, 'output', 'coverage_data'),
            os.path.join(settings.BASE_DIR, 'output', 'index')
        ]

        for directory in directories:
            ensure_directory_exists(directory)
            logger.info(f"Created directory: {directory}")

        result_dir = os.path.join(settings.MEDIA_ROOT, 'results', str(job_id))
        excludon_job_dir = os.path.join(settings.BASE_DIR, 'output', 'Excludons', job.job_name)

        # Clear any existing files in the job's excludon directory
        if os.path.exists(excludon_job_dir):
            for file in os.listdir(excludon_job_dir):
                os.remove(os.path.join(excludon_job_dir, file))
            logger.info(f"Cleaned existing files in: {excludon_job_dir}")

        # Log input files and directories
        logger.info(f"Working directory: {settings.BASE_DIR}")
        logger.info(f"Input files:")
        logger.info(f"FASTA: {job.fasta_file.path}")
        logger.info(f"FASTQ1: {job.fastq_file1.path}")
        logger.info(f"GFF: {job.gff_file.path}")
        if job.fastq_file2:
            logger.info(f"FASTQ2: {job.fastq_file2.path}")

        # Verify input files exist and are readable
        for file_path in [job.fasta_file.path, job.fastq_file1.path, job.gff_file.path]:
            if not os.path.exists(file_path):
                raise Exception(f"Input file not found: {file_path}")
            if not os.access(file_path, os.R_OK):
                raise Exception(f"Input file not readable: {file_path}")

        script_path = os.path.join(settings.BASE_DIR, 'scripts', 'main.sh')
        if not os.path.exists(script_path):
            raise Exception(f"Analysis script not found: {script_path}")

        # Build command with job name
        cmd = [
            script_path,
            '-f', job.fasta_file.path,
            '-1', job.fastq_file1.path,
            '-g', job.gff_file.path,
            '-t', str(job.threshold),
            '-j', '16',
            '-n', job.job_name
        ]

        if job.fastq_file2:
            cmd.extend(['-2', job.fastq_file2.path])
        if job.is_long_reads:
            cmd.append('-l')

        logger.info(f"Running command: {' '.join(cmd)}")

        # Set up environment with proper PATH and conda environment
        env = os.environ.copy()
        env['PATH'] = '/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/home/alvarosm/miniconda3/envs/excludon_env/bin:/home/alvarosm/miniconda3/condabin:' + env.get('PATH', '')

        # Run the analysis process with detailed logging
        try:
            logger.info("Starting analysis script execution...")
            process = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=True,
                cwd=settings.BASE_DIR,
                env=env
            )
            logger.info("===== Process Complete Output =====")
            logger.info("Command executed: %s", ' '.join(cmd))
            logger.info("STDOUT:\n%s", process.stdout)
            logger.info("STDERR:\n%s", process.stderr)
            logger.info("================================")

            if process.returncode != 0:
                raise Exception(f"Script returned error code {process.returncode}")

        except subprocess.CalledProcessError as e:
            logger.error("Command failed with error code: %d", e.returncode)
            logger.error("Command executed: %s", ' '.join(cmd))
            logger.error("STDOUT: %s", e.stdout)
            logger.error("STDERR: %s", e.stderr)
            raise Exception(f"Analysis process error:\nSTDOUT: {e.stdout}\nSTDERR: {e.stderr}")

        # Verify outputs with detailed logging
        logger.info(f"Checking contents of excludon_job_dir: {excludon_job_dir}")
        if os.path.exists(excludon_job_dir):
            files = os.listdir(excludon_job_dir)
            logger.info(f"Files found in output directory: {files}")
        else:
            logger.error(f"Output directory does not exist: {excludon_job_dir}")
            raise Exception("Output directory not found after analysis")

        # Check for output files with proper permissions
        files_found = False
        for file_type in ['Convergent', 'Divergent']:
            pattern = f'{file_type}_Excludons_'
            src_files = [f for f in os.listdir(excludon_job_dir) if f.startswith(pattern)]
            logger.info(f"Looking for {pattern} files, found: {src_files}")

            if src_files:
                src = os.path.join(excludon_job_dir, src_files[0])
                dst = os.path.join(result_dir, f'{file_type}_Excludons_{job.job_name}.csv')
                logger.info(f"Copying from {src} to {dst}")

                try:
                    # Nuevo método de copia
                    with open(src, 'rb') as fsrc:
                        content = fsrc.read()
                    # Asegurar que el directorio destino existe
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    # Escribir el archivo con permisos completos
                    with open(dst, 'wb') as fdst:
                        fdst.write(content)
                    os.chmod(dst, 0o777)
                    logger.info(f"Successfully copied {src} to {dst} and set permissions")
                    files_found = True
                except Exception as e:
                    logger.error(f"Error copying file {src} to {dst}: {str(e)}")
                    raise Exception(f"Failed to copy result file: {str(e)}")

        if not files_found:
            logger.error("No output files found matching expected patterns")
            logger.error(f"Directory contents: {os.listdir(excludon_job_dir)}")
            raise Exception("No output files were generated by the analysis")

        # Mark job as completed and start next job in queue
        job.complete_analysis()
        logger.info(f"Job {job_id} completed successfully")

        # Start next job in queue if any
        next_job = AnalysisJob.get_next_in_queue()
        if next_job:
            logger.info(f"Starting next job in queue: {next_job.id}")
            run_analysis_task.delay(next_job.id)

    except AnalysisJob.DoesNotExist:
        logger.error(f"Job {job_id} not found")
        return
    except Exception as e:
        logger.error(f"Error in job {job_id}: {str(e)}", exc_info=True)
        if 'job' in locals():
            job.fail_analysis(str(e))
            # Start next job in queue if this one failed
            next_job = AnalysisJob.get_next_in_queue()
            if next_job:
                logger.info(f"Starting next job in queue after failure: {next_job.id}")
                run_analysis_task.delay(next_job.id)

    finally:
        # Cleanup temporary files
        try:
            for temp_dir in ['alignment', 'coverage_data', 'index']:
                path = os.path.join(settings.BASE_DIR, 'output', temp_dir)
                if os.path.exists(path):
                    shutil.rmtree(path)
                    logger.info(f"Cleaned up temporary directory: {path}")
        except Exception as e:
            logger.warning(f"Error cleaning up temporary files: {str(e)}")



@shared_task
def cleanup_old_jobs():
    """Clean up old analysis files and maintain queue integrity"""
    logger.info("Starting cleanup task")
    cutoff = timezone.now() - timedelta(hours=24)
    old_jobs = AnalysisJob.objects.filter(created_at__lt=cutoff)

    for job in old_jobs:
        try:
            # Clean up results
            result_path = os.path.join(settings.MEDIA_ROOT, 'results', str(job.id))
            if os.path.exists(result_path):
                shutil.rmtree(result_path)

            # Clean up input files
            for field in ['fasta_file', 'fastq_file1', 'fastq_file2', 'gff_file']:
                file_field = getattr(job, field)
                if file_field:
                    file_path = file_field.path
                    if os.path.exists(file_path):
                        os.remove(file_path)

            job.delete()
            logger.info(f"Cleaned up job {job.id}")

        except Exception as e:
            logger.error(f"Error cleaning up job {job.id}: {str(e)}")

    # Update queue positions after cleanup
    AnalysisJob.update_queue_positions()
