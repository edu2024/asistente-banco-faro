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

---

> 🚧 *Proyecto en desarrollo activo*