"""
services/celery_app.py — Configuración principal de Celery.

Define la instancia de Celery que usan tanto la API (productor) como
los workers (consumidores). El broker y backend apuntan a Redis.

Variables de entorno requeridas:
    REDIS_URL=redis://redis:6379/0
"""

from __future__ import annotations

import os
from celery import Celery

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")

celery_app = Celery(
    "asistente_banco_faro",
    broker=REDIS_URL,
    backend=REDIS_URL,
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_track_started=True,
    task_time_limit=300,          # hard kill after 5 min
    task_soft_time_limit=240,
    result_expires=86400,          # results expire after 1 day
)

# Auto-descubrir tareas en services/tasks/
celery_app.autodiscover_tasks(["services.tasks"])