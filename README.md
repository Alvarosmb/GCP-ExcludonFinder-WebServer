# ExcludonFinder Web Server

Django interface for [ExcludonFinder](https://github.com/Alvarosmb/ExcludonFinder) deployed on **Google Cloud Platform**.  
**Live:** https://excludonfinder-unavarra.com/

## Key Features

**Cloud Infrastructure (GCP)**
- Custom Compute Engine VM (10 vCPU, 30GB RAM)
- Bioinformatics pipeline runs entirely in the cloud
- Nginx + Gunicorn production stack

**Job Management**
- Celery + Redis asynchronous queue system
- Real-time status tracking and queue position
- Automatic resource cleanup and 1-hour time limits

## Tech Stack
Django · Celery · Redis · GCP Compute Engine · Nginx

---
*Core bioinformatics algorithm: https://github.com/Alvarosmb/ExcludonFinder*
