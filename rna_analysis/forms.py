from django import forms
from django.core.exceptions import ValidationError
from django.template.defaultfilters import filesizeformat
from .models import AnalysisJob
import os
import gzip

class AnalysisJobForm(forms.ModelForm):
   MAX_FASTA_SIZE = 900 * 1024 * 1024  # 500MB
   MAX_FASTQ_SIZE = 20 * 1024 * 1024 * 1024  # 20GB
   MAX_GFF_SIZE = 900 * 1024 * 1024  # 500MB

   class Meta:
       model = AnalysisJob
       fields = ['job_name', 'fasta_file', 'fastq_file1', 'fastq_file2',
                'gff_file', 'threshold', 'is_long_reads']
       widgets = {
           'job_name': forms.TextInput(attrs={
               'class': 'form-control',
               'placeholder': 'Enter a descriptive name for your analysis'
           }),
           'fasta_file': forms.FileInput(attrs={
               'class': 'form-control'
           }),
           'fastq_file1': forms.FileInput(attrs={
               'class': 'form-control'
           }),
           'fastq_file2': forms.FileInput(attrs={
               'class': 'form-control'
           }),
           'gff_file': forms.FileInput(attrs={
               'class': 'form-control'
           }),
           'threshold': forms.NumberInput(attrs={
               'class': 'form-control',
               'step': '0.1',
               'min': '0',
               'max': '1'
           }),
           'is_long_reads': forms.CheckboxInput(attrs={
               'class': 'form-check-input'
           })
       }

   def clean_job_name(self):
       job_name = self.cleaned_data.get('job_name')
       if job_name:
           invalid_chars = '<>:"/\\|?*'
           if any(char in job_name for char in invalid_chars):
               raise ValidationError(
                   f"Job name contains invalid characters. Please avoid: {invalid_chars}"
               )
           if AnalysisJob.objects.filter(job_name=job_name).exists():
               raise ValidationError("This job name is already in use.")
       return job_name

   def check_fasta_content(self, file):
       try:
           first_line = file.readline().decode('utf-8').strip()
           file.seek(0)  # Reset file pointer
           if not first_line.startswith('>'):
               raise forms.ValidationError("Invalid FASTA file format: must start with '>'")
       except UnicodeDecodeError:
           raise forms.ValidationError("Invalid file encoding")

   def check_gff_content(self, file):
       try:
           line = file.readline()
           while line.startswith(b'#'):
               line = file.readline()
           decoded_line = line.decode('utf-8').strip()
           parts = decoded_line.split('\t')
           if len(parts) != 9:
               raise forms.ValidationError("Invalid GFF/GTF format: must have 9 tab-separated fields")
           file.seek(0)
       except UnicodeDecodeError:
           raise forms.ValidationError("Invalid file encoding")
       except Exception as e:
           raise forms.ValidationError(f"Invalid GFF/GTF format: {str(e)}")

   def check_fastq_content(self, file):
       try:
           first_bytes = file.read(2)
           file.seek(0)

           if first_bytes.startswith(b'\x1f\x8b'):  # Gzip magic number
               with gzip.GzipFile(fileobj=file) as gz:
                   first_line = gz.readline().decode('utf-8').strip()
           else:
               first_line = file.readline().decode('utf-8').strip()

           if not first_line.startswith('@'):
               raise forms.ValidationError("Invalid FASTQ file format: must start with '@'")

           file.seek(0)
       except Exception as e:
           raise forms.ValidationError(f"Invalid FASTQ format: {str(e)}")

   def _validate_file(self, field_name, max_size, extensions, check_content_method):
       file = self.cleaned_data.get(field_name)
       if not file and field_name != 'fastq_file2':  # fastq_file2 is optional
           raise ValidationError(f"Please select a file.")

       filename = file.name.lower()
       valid_extension = any(filename.endswith(ext) for ext in extensions)
       
       if not valid_extension:
           raise ValidationError(f"Invalid file extension. Allowed: {', '.join(extensions)}")

       if file.size > max_size:
           raise ValidationError(
               f"File too large. Maximum size is {filesizeformat(max_size)}. "
               f"Uploaded file is {filesizeformat(file.size)}"
           )

       check_content_method(file)
       return file

   def clean_fasta_file(self):
       return self._validate_file(
           'fasta_file',
           self.MAX_FASTA_SIZE,
           ['.fasta', '.fna', '.fa', '.fas'],
           self.check_fasta_content
       )

   def clean_gff_file(self):
       return self._validate_file(
           'gff_file',
           self.MAX_GFF_SIZE,
           ['.gff', '.gff3', '.gtf'],
           self.check_gff_content
       )

   def clean_fastq_file1(self):
       return self._validate_file(
           'fastq_file1',
           self.MAX_FASTQ_SIZE,
           ['.fastq', '.fq', '.fastq.gz', '.fq.gz'],
           self.check_fastq_content
       )

   def clean_fastq_file2(self):
       if 'fastq_file2' in self.cleaned_data and self.cleaned_data['fastq_file2']:
           return self._validate_file(
               'fastq_file2',  
               self.MAX_FASTQ_SIZE,
               ['.fastq', '.fq', '.fastq.gz', '.fq.gz'],
               self.check_fastq_content
           )
       return None

   def clean_threshold(self):
       threshold = self.cleaned_data.get('threshold')
       if threshold is not None:
           if threshold < 0 or threshold > 1:
               raise ValidationError("Threshold must be between 0 and 1")
       return threshold

   def clean(self):
       cleaned_data = super().clean()
       is_long_reads = cleaned_data.get('is_long_reads')
       fastq_file2 = cleaned_data.get('fastq_file2')

       if is_long_reads and fastq_file2:
           self.add_error(
               'fastq_file2',
               "Long-read data should only have one FASTQ file. "
               "Please remove the second file."
           )
       return cleaned_data

   def get_initial_progress(self):
       return {
           'current_stage': 'initializing',
           'message': 'Setting up analysis pipeline',
           'percentage': 0
       }
