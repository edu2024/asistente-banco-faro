-- =============================================================
-- Migration: 001_create_job_runs
-- Descripción: Tabla de orquestación nocturna para scripts
--              en segundo plano (Ticket #DEV-53).
-- =============================================================

CREATE TABLE IF NOT EXISTS job_runs (
  id            SERIAL PRIMARY KEY,
  job_name      VARCHAR(64) NOT NULL,
  target_date   DATE NOT NULL,
  status        VARCHAR(16) NOT NULL
                CHECK (status IN ('pending', 'processing', 'completed', 'failed')),
  started_at    TIMESTAMPTZ,
  finished_at   TIMESTAMPTZ,
  error_message TEXT,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_job_runs_name_status
  ON job_runs (job_name, status);

CREATE INDEX IF NOT EXISTS idx_job_runs_name_date
  ON job_runs (job_name, target_date);