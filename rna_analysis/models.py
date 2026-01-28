# rna_analysis/models.py
from django.db import models
from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.core.exceptions import ValidationError
from django.utils import timezone
import os

def validate_file_size(value):
    """Validate file size is under 20GB"""
    filesize = value.size
    if filesize > 20 * 1024 * 1024 * 1024:  # 20GB
        raise ValidationError("File too large. Maximum size is 20GB")

class AnalysisJob(models.Model):
    """Model for RNA analysis jobs with progress tracking and queue system"""
    STATUS_CHOICES = [
        ('queued', 'Queued'),  # New status for queued jobs
        ('running', 'Running'),
        ('completed', 'Completed'),
        ('failed', 'Failed')
    ]

    # Basic fields
    job_name = models.CharField(
        max_length=100,
        unique=True,
        help_text="A unique name to identify your analysis"
    )

    # Input files with size validation
    fasta_file = models.FileField(
        upload_to='uploads/fasta',
        validators=[validate_file_size],
        help_text="Reference genome file (FASTA format)"
    )
    fastq_file1 = models.FileField(
        upload_to='uploads/fastq',
        validators=[validate_file_size],
        help_text="Forward reads file (FASTQ format)"
    )
    fastq_file2 = models.FileField(
        upload_to='uploads/fastq',
        validators=[validate_file_size],
        null=True,
        blank=True,
        help_text="Reverse reads file for paired-end data (optional)"
    )
    gff_file = models.FileField(
        upload_to='uploads/gff',
        validators=[validate_file_size],
        help_text="Gene annotations file (GFF/GTF format)"
    )

    # Analysis parameters
    threshold = models.FloatField(
        default=0.5,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
        help_text="Coverage threshold between 0 and 1"
    )
    is_long_reads = models.BooleanField(
        default=False,
        help_text="Check this if using long-read sequencing data"
    )

    # Queue and tracking fields
    queue_position = models.IntegerField(
        null=True, 
        blank=True,
        help_text="Position in the analysis queue"
    )
    queued_at = models.DateTimeField(
        null=True, 
        blank=True,
        help_text="When the job was added to the queue"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='queued'  # Changed default to queued
    )
    error_message = models.TextField(blank=True, null=True)
    progress = models.JSONField(
        default=dict,
        help_text="Store progress information"
    )

    class Meta:
        ordering = ['queued_at', '-created_at']  # Order by queue position first
        indexes = [
            models.Index(fields=['status']),
            models.Index(fields=['created_at']),
            models.Index(fields=['queued_at']),
            models.Index(fields=['queue_position']),
        ]

    def __str__(self):
        if self.status == 'queued' and self.queue_position:
            return f"{self.job_name} (Queued: Position {self.queue_position})"
        return f"{self.job_name} ({self.get_status_display()})"

    def get_result_dir(self):
        """Get the directory path for results"""
        return os.path.join(settings.MEDIA_ROOT, 'results', str(self.id))

    def get_convergent_path(self):
        """Get the path for convergent excludons results"""
        return os.path.join(self.get_result_dir(), f'Convergent_Excludons_{self.job_name}.csv')

    def get_divergent_path(self):
        """Get the path for divergent excludons results"""
        return os.path.join(self.get_result_dir(), f'Divergent_Excludons_{self.job_name}.csv')

    def get_progress_percentage(self):
        """Calculate overall progress percentage"""
        return self.progress.get('percentage', 0)

    def update_progress(self, stage, message=None, percentage=None):
        """Update job progress information"""
        self.progress = {
            'current_stage': stage,
            'message': message or self.progress.get('message', ''),
            'percentage': percentage if percentage is not None else self.progress.get('percentage', 0)
        }
        self.save(update_fields=['progress'])

    @classmethod
    def get_queue_position(cls):
        """Get the next available queue position"""
        return cls.objects.filter(status='queued').count() + 1

    @classmethod
    def get_running_jobs(cls):
        """Get the number of currently running jobs"""
        return cls.objects.filter(status='running').count()

    @classmethod
    def get_next_in_queue(cls):
        """Get the next job in the queue"""
        return cls.objects.filter(status='queued').order_by('queued_at').first()

    @classmethod
    def update_queue_positions(cls):
        """Update queue positions for all queued jobs"""
        queued_jobs = cls.objects.filter(status='queued').order_by('queued_at')
        for position, job in enumerate(queued_jobs, 1):
            if job.queue_position != position:
                job.queue_position = position
                job.save(update_fields=['queue_position'])

    def move_to_queue(self):
        """Move job to queue and set initial queue position"""
        self.status = 'queued'
        self.queued_at = timezone.now()
        self.queue_position = AnalysisJob.get_queue_position()
        self.save(update_fields=['status', 'queued_at', 'queue_position'])
        
    def start_analysis(self):
        """Mark job as running and update queue"""
        self.status = 'running'
        self.started_at = timezone.now()
        self.queue_position = None
        self.save(update_fields=['status', 'started_at', 'queue_position'])
        AnalysisJob.update_queue_positions()

    def complete_analysis(self):
        """Mark job as completed and update queue"""
        self.status = 'completed'
        self.completed_at = timezone.now()
        self.save(update_fields=['status', 'completed_at'])
        AnalysisJob.update_queue_positions()

    def fail_analysis(self, error_message):
        """Mark job as failed and update queue"""
        self.status = 'failed'
        self.error_message = error_message
        self.save(update_fields=['status', 'error_message'])
        AnalysisJob.update_queue_positions()

    def save(self, *args, **kwargs):
        """Override save method to handle directories and queue"""
        is_new = not self.pk
        
        if is_new:
            self.queued_at = timezone.now()  # Set initial queue time
            
        super().save(*args, **kwargs)
        
        if is_new:
            os.makedirs(self.get_result_dir(), exist_ok=True)
            self.move_to_queue()  # Initialize queue position

    def clean(self):
        """Validate model data"""
        if self.threshold is not None:
            if self.threshold < 0 or self.threshold > 1:
                raise ValidationError({
                    'threshold': 'Threshold must be between 0 and 1'
                })

        if self.is_long_reads and self.fastq_file2:
            raise ValidationError({
                'fastq_file2': 'Long-read data should only have one FASTQ file'
            })

    def delete(self, *args, **kwargs):
        """Override delete method to clean up files and update queue"""
        # Delete uploaded files
        if self.fasta_file:
            if os.path.isfile(self.fasta_file.path):
                os.remove(self.fasta_file.path)
        if self.fastq_file1:
            if os.path.isfile(self.fastq_file1.path):
                os.remove(self.fastq_file1.path)
        if self.fastq_file2:
            if os.path.isfile(self.fastq_file2.path):
                os.remove(self.fastq_file2.path)
        if self.gff_file:
            if os.path.isfile(self.gff_file.path):
                os.remove(self.gff_file.path)

        # Delete results directory
        result_dir = self.get_result_dir()
        if os.path.exists(result_dir):
            import shutil
            shutil.rmtree(result_dir)

        super().delete(*args, **kwargs)
        
        # Update queue positions after deletion
        if self.status == 'queued':
            AnalysisJob.update_queue_positions()
