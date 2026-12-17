-- 002_dlq_tasks.sql
-- Tabla de Dead-Letter Queue para tareas Celery fallidas.
-- Ejecutar contra la base de datos PostgreSQL antes de poner en marcha el worker.

CREATE TABLE IF NOT EXISTS dlq_tasks (
    id          SERIAL PRIMARY KEY,
    task_id     VARCHAR(64) NOT NULL UNIQUE,
    task_name   VARCHAR(128) NOT NULL,
    attempt     INTEGER NOT NULL DEFAULT 1,
    error_message TEXT NOT NULL DEFAULT '',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_dlq_tasks_task_id ON dlq_tasks (task_id);
CREATE INDEX IF NOT EXISTS idx_dlq_tasks_created_at ON dlq_tasks (created_at DESC);