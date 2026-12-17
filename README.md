# 🤖 Asistente Banco Faro

Agente inteligente para **Banco Faro** — Asistente virtual con capacidades RAG.

---

## 🎯 Objetivo

Construir un asistente virtual inteligente para Banco Faro que permita:
- Responder consultas de clientes usando información contextual (RAG)
- Procesar documentos y extraer información relevante
- Proveer recomendaciones personalizadas basadas en el perfil del cliente

## 📁 Estructura del Proyecto

```
asistente-banco-faro/
│
├── 📓 notebooks/          ← Jupyter Notebooks (exploración y prototipado)
│   └── 01_asistente_banco_faro.ipynb
│
├── 📦 src/                ← Código fuente
│   ├── app.py             ← Punto de entrada principal
│   ├── utils.py           ← Funciones auxiliares (db, carga de datos)
│   └── __init__.py
│
├── 📊 data/               ← Datos en diferentes etapas
│   ├── raw/               ← Datos crudos (sin procesar)
│   ├── interim/           ← Datos transformados temporalmente
│   ├── processed/         ← Datos listos para análisis/modelos
│   └── new/               ← Datos nuevos para predicción
│
├── 🧠 models/             ← Modelos entrenados (`.joblib`, `.pkl`)
│
├── ⚙️ .devcontainer/      ← Configuración para Codespaces
├── ⚙️ .vscode/            ← Configuración de VS Code
│
├── 📄 .env.example        ← Variables de entorno (template)
├── 📄 .gitignore
├── 📄 requirements.txt    ← Dependencias del proyecto
└── 📄 README.md           ← Este archivo
```

## 🚀 Primeros Pasos

### En Codespaces (recomendado)

Solo abre el repositorio en GitHub y crea un Codespace. La configuración se instala automáticamente.

### En local

1. Clona el repositorio:
   ```bash
   git clone https://github.com/edu2024/asistente-banco-faro.git
   cd asistente-banco-faro
   ```

2. Crea y activa el entorno virtual:
   ```bash
   python -m venv .venv
   source .venv/bin/activate   # Linux/Mac
   # .\.venv\Scripts\Activate.ps1  # Windows
   ```

3. Instala dependencias:
   ```bash
   pip install -r requirements.txt
   ```

4. Abre el notebook:
   ```bash
   code notebooks/01_asistente_banco_faro.ipynb
   ```

## 🛠️ Stack Tecnológico

- **Python** 3.14+
- **Jupyter Notebooks** — Exploración y prototipado
- **Pandas / NumPy / Scikit-learn** — Data science
- **RAG (Retrieval Augmented Generation)** — Contexto inteligente
- **SQLAlchemy** — Conexión a bases de datos
- **Celery + Redis** — Cola de tareas asíncronas y broker de mensajes
- **Flower** — Monitor web de tareas Celery

---

## ⚡ Procesamiento Asíncrono (Celery + Redis)

El pipeline de RFP Intake se ejecuta de forma asíncrona mediante **Celery** con **Redis** como broker y backend de resultados.

### Arquitectura

```
POST /api/rfp/upload
       │
       ▼
  ┌───────────┐    delay()     ┌──────────────┐    consume    ┌──────────────┐
  │  FastAPI   │ ──────────►   │   Redis      │ ◄──────────   │  Celery      │
  │  (prod.)   │               │  (broker)     │               │  Worker      │
  └───────────┘               └──────────────┘               └──────┬───────┘
       │                                                            │
       │ 202 Accepted                                               │ run_pipeline_graph
       │ {"task_id", "ticket_id"}                                   │
       │                                                            ▼
       │                                               ┌──────────────────┐
       │                                               │  PostgreSQL      │
       │◄──────────── GET /tasks/{task_id} ───────────│  (result backend)│
                                                      └──────────────────┘
```

### Servicios

| Servicio | Puerto | Descripción |
|----------|--------|-------------|
| FastAPI | `8000` | API REST (productor de tareas) |
| Redis | `6379` | Broker de mensajes y backend de resultados |
| Celery Worker | — | Consumidor de tareas (`generate_report`) |
| Flower | `5555` | Monitor web de Celery |

### Inicio rápido

```bash
# 1. Iniciar Redis + Flower
docker compose up -d

# 2. Iniciar el worker de Celery
celery -A services.celery_app worker --loglevel=info --concurrency=2

# 3. Iniciar la API
python -m services.agent.main

# 4. Subir un RFP (vuelve 202 Accepted inmediatamente)
curl -X POST -F "file=@rfp.pdf" http://localhost:8000/api/rfp/upload

# 5. Consultar estado de la tarea
curl http://localhost:8000/api/rfp/tasks/<task_id>
```

### Variables de entorno

| Variable | Defecto | Descripción |
|----------|---------|-------------|
| `REDIS_URL` | `redis://localhost:6379/0` | URL de conexión a Redis |
| `DATABASE_URL` | `postgresql://...` | URL de la base de datos PostgreSQL |
| `RFP_STORAGE_DIR` | `data/raw/rfp/` | Directorio de almacenamiento de PDFs |

### Dead-Letter Queue (DLQ)

Las tareas que fallan tras **3 reintentos** con backoff exponencial (10s, 20s, 40s) se registran en la tabla `dlq_tasks` para su revisión posterior.

```sql
SELECT * FROM dlq_tasks ORDER BY created_at DESC LIMIT 10;
```

### Monitor Flower

Abrir en el navegador: [http://localhost:5555](http://localhost:5555)

---

> 🚧 *Proyecto en desarrollo activo*