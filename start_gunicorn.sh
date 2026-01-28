#!/bin/bash
cd /home/alvarosm/excludon_web/excludon_web_copy1
source ~/miniconda3/etc/profile.d/conda.sh
conda activate excludon_env

gunicorn excludon_project.wsgi:application \
    --bind 127.0.0.1:8000 \
    --workers 3 \
    --timeout 7200 \
    --log-level debug \
    --limit-request-line 0 \
    --limit-request-fields 32768 \
    --limit-request-field_size 0 \
    --keep-alive 5 \
    --access-logfile=- \
    --error-logfile=- \
    --capture-output
