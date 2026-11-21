from celery import Celery
from celery.schedules import crontab

from app.config import settings

celery = Celery("screenwise", broker=settings.redis_url, backend=settings.redis_url, include=["app.workers.tasks"])
celery.conf.update(
    task_always_eager=settings.celery_eager,
    task_eager_propagates=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_ignore_result=True,
    timezone="UTC",
    beat_schedule={
        "interview-reminders": {"task": "app.workers.tasks.send_reminders", "schedule": 300.0},
        "booking-followups": {"task": "app.workers.tasks.booking_followups", "schedule": 900.0},
        "rejection-emails": {"task": "app.workers.tasks.send_rejection_emails", "schedule": 900.0},
        "data-retention": {"task": "app.workers.tasks.retention_cleanup", "schedule": crontab(hour=2, minute=30)},
    },
)
