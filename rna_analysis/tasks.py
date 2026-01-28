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


def cleanup_job_files(job):
    """Limpia archivos de input de un job específico"""
    try:
        for field in ['fasta_file', 'fastq_file1', 'fastq_file2', 'gff_file']:
            file_field = getattr(job, field)
            if file_field:
                file_path = file_field.path
                if os.path.exists(file_path):
                    os.remove(file_path)
                    logger.info(f"Deleted input file: {file_path}")
    except Exception as e:
        logger.warning(f"Error deleting input files for job {job.id}: {str(e)}")


@shared_task(queue='analysis')
def run_analysis_task(job_id):
    """Run RNA analysis with queue management and improved error handling"""
    logger.info(f"Starting analysis task for job {job_id}")

    try:
        job = AnalysisJob.objects.get(id=job_id)

        running_jobs = AnalysisJob.objects.filter(status='running').exclude(id=job_id).count()

        if running_jobs > 0:
            logger.info(f"Other jobs running, queuing job {job_id}")
            job.move_to_queue()
            run_analysis_task.apply_async(args=[job_id], countdown=60)
            return

        logger.info(f"Starting analysis for job {job_id}")
        job.start_analysis()

        # ✅ FIX: Correct directory structure - job_name/Excludons not Excludons/job_name
        directories = [
            os.path.join(settings.MEDIA_ROOT, 'results', str(job_id)),
            os.path.join(settings.BASE_DIR, 'output', job.job_name),
            os.path.join(settings.BASE_DIR, 'output', 'alignment'),
            os.path.join(settings.BASE_DIR, 'output', 'coverage_data'),
            os.path.join(settings.BASE_DIR, 'output', 'index')
        ]

        for directory in directories:
            ensure_directory_exists(directory)
            logger.info(f"Created directory: {directory}")

        result_dir = os.path.join(settings.MEDIA_ROOT, 'results', str(job_id))
        # ✅ FIX: Correct path - output/job_name/Excludons (not output/Excludons/job_name)
        excludon_job_dir = os.path.join(settings.BASE_DIR, 'output', job.job_name, 'Excludons')

        if os.path.exists(excludon_job_dir):
            for file in os.listdir(excludon_job_dir):
                os.remove(os.path.join(excludon_job_dir, file))
            logger.info(f"Cleaned existing files in: {excludon_job_dir}")

        logger.info(f"Working directory: {settings.BASE_DIR}")
        logger.info(f"Input files:")
        logger.info(f"FASTA: {job.fasta_file.path}")
        logger.info(f"FASTQ1: {job.fastq_file1.path}")
        logger.info(f"GFF: {job.gff_file.path}")
        if job.fastq_file2:
            logger.info(f"FASTQ2: {job.fastq_file2.path}")

        for file_path in [job.fasta_file.path, job.fastq_file1.path, job.gff_file.path]:
            if not os.path.exists(file_path):
                raise Exception(f"Input file not found: {file_path}")
            if not os.access(file_path, os.R_OK):
                raise Exception(f"Input file not readable: {file_path}")

        script_path = os.path.join(settings.BASE_DIR, 'scripts', 'main.sh')
        if not os.path.exists(script_path):
            raise Exception(f"Analysis script not found: {script_path}")

        cmd = [
            script_path,
            '-f', job.fasta_file.path,
            '-1', job.fastq_file1.path,
            '-g', job.gff_file.path,
            '-t', str(job.threshold),
            '-j', '8',
            '-n', job.job_name
        ]

        if job.fastq_file2:
            cmd.extend(['-2', job.fastq_file2.path])
        if job.is_long_reads:
            cmd.append('-l')

        logger.info(f"Running command: {' '.join(cmd)}")

        env = os.environ.copy()
        env['PATH'] = '/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/home/alvarosm/miniconda3/envs/excludon_env/bin:/home/alvarosm/miniconda3/condabin:' + env.get('PATH', '')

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

            if process.returncode == 0:
                logger.info("Analysis output:")
                logger.info(process.stdout)
                logger.info("Analysis errors/warnings:")
                logger.info(process.stderr)

                # Debug output files
                for root, dirs, files in os.walk(excludon_job_dir):
                    logger.info(f"Files in {root}: {files}")
                    for file in files:
                        filepath = os.path.join(root, file)
                        filesize = os.path.getsize(filepath)
                        logger.info(f"File {filepath}: {filesize} bytes")

                        # Log first few lines of each file
                        try:
                            with open(filepath, 'r') as f:
                                lines = f.readlines()[:5]
                                logger.info(f"First 5 lines of {filepath}:")
                                logger.info(''.join(lines))
                        except Exception as e:
                            logger.warning(f"Could not read file {filepath}: {str(e)}")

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

        # ✅ FIX: Copy result files with flexible filename matching
        convergent_file = None
        divergent_file = None

        if os.path.exists(excludon_job_dir):
            logger.info(f"Searching for result files in: {excludon_job_dir}")
            files_in_dir = os.listdir(excludon_job_dir)
            logger.info(f"Files found in directory: {files_in_dir}")
            
            for file in files_in_dir:
                # Use case-insensitive search and look for any CSV with the expected prefix
                # This handles the mismatch between job_name and sample name
                if 'convergent_excludons' in file.lower() and file.endswith('.csv'):
                    convergent_file = os.path.join(excludon_job_dir, file)
                    dest_file = os.path.join(result_dir, f'Convergent_Excludons_{job.job_name}.csv')
                    shutil.copy(convergent_file, dest_file)
                    logger.info(f"✓ Found and copied convergent results:")
                    logger.info(f"  Source: {file}")
                    logger.info(f"  Destination: {dest_file}")
                elif 'divergent_excludons' in file.lower() and file.endswith('.csv'):
                    divergent_file = os.path.join(excludon_job_dir, file)
                    dest_file = os.path.join(result_dir, f'Divergent_Excludons_{job.job_name}.csv')
                    shutil.copy(divergent_file, dest_file)
                    logger.info(f"✓ Found and copied divergent results:")
                    logger.info(f"  Source: {file}")
                    logger.info(f"  Destination: {dest_file}")
        else:
            logger.error(f"Output directory does not exist: {excludon_job_dir}")

        if convergent_file and divergent_file:
            logger.info("✓ Analysis completed successfully - both result files found")
            logger.info(f"  Convergent: {os.path.basename(convergent_file)}")
            logger.info(f"  Divergent: {os.path.basename(divergent_file)}")
            job.complete_analysis()

            # Borrar archivos de input inmediatamente después de éxito
            cleanup_job_files(job)

            # Start next job in queue
            next_job = AnalysisJob.get_next_in_queue()
            if next_job:
                logger.info(f"Starting next job in queue: {next_job.id}")
                run_analysis_task.delay(next_job.id)
        else:
            # Detailed error message showing what was found
            error_details = [
                f"Required result files not found after analysis",
                f"Expected directory: {excludon_job_dir}",
                f"Directory exists: {os.path.exists(excludon_job_dir)}",
            ]
            
            if os.path.exists(excludon_job_dir):
                error_details.append(f"Files in directory: {os.listdir(excludon_job_dir)}")
            
            error_details.extend([
                f"Convergent file found: {convergent_file is not None}",
                f"Divergent file found: {divergent_file is not None}",
            ])
            
            error_msg = "\n".join(error_details)
            logger.error(error_msg)
            raise Exception(error_msg)

    except AnalysisJob.DoesNotExist:
        logger.error(f"Job {job_id} not found")
        return
    except Exception as e:
        logger.error(f"Error in job {job_id}: {str(e)}", exc_info=True)
        if 'job' in locals():
            job.fail_analysis(str(e))

            # Borrar archivos de input incluso si falla
            cleanup_job_files(job)

            next_job = AnalysisJob.get_next_in_queue()
            if next_job:
                logger.info(f"Starting next job in queue after failure: {next_job.id}")
                run_analysis_task.delay(next_job.id)

    finally:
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
    """Limpia jobs antiguos y sus archivos - se ejecuta cada hora"""
    logger.info("Starting cleanup task for old jobs")
    # Reducido de 24h a 2h
    cutoff = timezone.now() - timedelta(hours=2)
    old_jobs = AnalysisJob.objects.filter(created_at__lt=cutoff)

    for job in old_jobs:
        try:
            # Clean up results
            result_path = os.path.join(settings.MEDIA_ROOT, 'results', str(job.id))
            if os.path.exists(result_path):
                shutil.rmtree(result_path)
                logger.info(f"Deleted results directory: {result_path}")

            # Clean up input files
            cleanup_job_files(job)

            job.delete()
            logger.info(f"Cleaned up old job {job.id}")

        except Exception as e:
            logger.error(f"Error cleaning up job {job.id}: {str(e)}")

    # Update queue positions after cleanup
    AnalysisJob.update_queue_positions()


@shared_task
def cleanup_orphan_files():
    """Limpia archivos uploads huérfanos sin job asociado"""
    logger.info("Starting cleanup of orphan upload files")

    try:
        uploads_dir = os.path.join(settings.MEDIA_ROOT, 'uploads')

        # Obtener IDs de todos los jobs activos
        active_jobs = AnalysisJob.objects.all()
        active_files = set()

        for job in active_jobs:
            for field in ['fasta_file', 'fastq_file1', 'fastq_file2', 'gff_file']:
                file_field = getattr(job, field)
                if file_field:
                    active_files.add(os.path.abspath(file_field.path))

        # Recorrer carpetas de uploads
        deleted_count = 0
        freed_space = 0

        for subdir in ['fasta', 'fastq', 'gff']:
            subdir_path = os.path.join(uploads_dir, subdir)
            if not os.path.exists(subdir_path):
                continue

            for filename in os.listdir(subdir_path):
                filepath = os.path.join(subdir_path, filename)

                # Si el archivo no está asociado a ningún job activo
                if os.path.abspath(filepath) not in active_files:
                    try:
                        file_size = os.path.getsize(filepath)
                        os.remove(filepath)
                        deleted_count += 1
                        freed_space += file_size
                        logger.info(f"Deleted orphan file: {filepath}")
                    except Exception as e:
                        logger.warning(f"Could not delete {filepath}: {str(e)}")

        freed_mb = freed_space / (1024 * 1024)
        logger.info(f"Cleanup complete: {deleted_count} orphan files deleted, {freed_mb:.2f} MB freed")

    except Exception as e:
        logger.error(f"Error in orphan file cleanup: {str(e)}")
