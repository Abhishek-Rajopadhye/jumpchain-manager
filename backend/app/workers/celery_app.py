from celery import Celery
from app.core.config import settings

celery_app = Celery(
    "jumpchain",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=[
        "app.workers.tasks.parse_document",
        "app.workers.tasks.embed_document",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
)
