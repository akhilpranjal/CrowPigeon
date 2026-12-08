"""Celery application and the periodic housekeeping schedule.

Run a worker and a scheduler (both need Redis):

    celery -A app.worker.celery_app worker --loglevel=info --pool=solo
    celery -A app.worker.celery_app beat --loglevel=info

`--pool=solo` is only needed on Windows; on Linux the default prefork pool is
preferred.
"""

from celery import Celery
from celery.schedules import crontab

from . import config

celery_app = Celery(
    'crowpigeon',
    broker=config.CELERY_BROKER_URL,
    include=['app.tasks'],
)

celery_app.conf.update(
    task_serializer='json',
    result_serializer='json',
    accept_content=['json'],
    timezone='UTC',
    enable_utc=True,
    task_ignore_result=True,
    broker_connection_retry_on_startup=True,
    beat_schedule={
        'delete-old-messages': {
            'task': 'app.tasks.delete_old_messages',
            'schedule': crontab(minute=0),
        },
        'delete-inactive-rooms': {
            'task': 'app.tasks.delete_inactive_rooms',
            'schedule': crontab(minute=30),
        },
        'delete-expired-sessions': {
            'task': 'app.tasks.delete_expired_sessions',
            'schedule': crontab(minute=0, hour=3),
        },
    },
)
