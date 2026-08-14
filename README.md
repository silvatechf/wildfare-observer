
# 🔥 Wildfire Observer 🇪🇸 <img src="https://flagicons.lipis.dev/flags/4x3/es.svg" width="30" alt="España">

Plataforma avançada de inteligencia geoespacial, **automatización analítica impulsada por IA** y apoyo humanitario para la mitigación y respuesta táctica ante incendios forestales.

El **Wildfire Observer** automatiza la ingestión y el cruce de telemetría atmosférica en tiempo real (Open-Meteo), focos activos de satélite (NASA FIRMS) y modelos matemáticos de propagación física de alta precisión, empleando motores inteligentes en Python para anticipar el comportamiento del fuego y calcular corredores de evacuación seguros en tiempo récord.

![alt text](assets/img1.png)

> **Principio de Gobernanza y Seguridad Humana:** Todas las capacidades analíticas y de automatización por IA operan estrictamente bajo supervisión humana (*Human-in-the-Loop*). La decisión operativa final recae sobre los equipos de emergencia y protección civil. Ningún algoritmo automatiza decisiones de vida o muerte.

---

##  Automatización Inteligente y Arquitectura de IA

El núcleo del sistema está diseñado bajo una sólida base de ingeniería de software, automatización avanzada en Python y principios de *Detection-as-Code* (DaC):

### 1. Motores de Ingestión y Análisis Automatizado en Python
* **Triage Automatizado de Telemetría:** Pipelines en Python diseñados para procesar, normalizar y evaluar variables meteorológicas y anomalías térmicas en tiempo real, reduciendo la fatiga de alertas operativas.
* **Inteligencia Geoespacial Dinámica:** Automatización del cálculo de velocidad de propagación (*ROS*) y frentes de llama mediante la integración directa del núcleo físico de referencia (*BehavePlus* / USDA) a través de bindings optimizados.

![alt text](assets/img2.png)

### 2. Arquitectura de Seguridad y Salvaguarda Comunitaria (*Secure Code*)
* **Inmutabilidad de Decisiones:** Los agentes de IA procesan simulaciones complejas, pero el pipeline de decisión jamás ejecuta acciones autónomas sobre el terreno, eliminando riesgos de errores sistémicos.
* **Verificación Criptográfica HMAC-SHA256:** Los nodos de sensores IoT desplegados en campo firman digitalmente sus lecturas. El backend valida de forma mandatoria dicha firma antes de que cualquier dato automatizado ingrese al motor analítico.

---

##  Cómo Usar la Plataforma (Guía Operativa)

Para desplegar y utilizar el sistema automatizado en campo o en centros de control:

1. **Configuración del Entorno:**
   * Clone el repositorio e instale las dependencias del sistema en Python.
   * Configure su archivo `.env` con sus claves de acceso satelital (NASA FIRMS) y credenciales de seguridad.

2. **Inicialización del Servidor Táctico:**
   * Ejecute el servidor local con la API de alta disponibilidad:
     ```bash
     uvicorn api.main:app --reload
     ```
   * Acceda al panel de control integrado o a la documentación interactiva en `http://localhost:8000/docs`.

3. **Automatización y Evaluación de Zonas de Riesgo:**
   * Utilice los preajustes (*presets*) regionales para evaluar áreas críticas de forma instantánea.
   * El sistema automatizará la consulta de clima y satélites para entregar métricas de velocidad de avance (*ROS*) y corredores de evacuación recomendados.

---

##  Despliegue Operativo

```bash
python -m ensurepip --default-pip
python -m pip install --upgrade pip
pip install -r requirements.txt

python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Configura tus credenciales y secretos en el archivo .env

uvicorn api.main:app --reload
```


## 📂 Estructura del Sistema

```text
core/
  fire_physics.py     # Motor automatizado de comportamiento y propagación física
  data_ingestion.py   # Pipelines de ingestión satelital (NASA FIRMS) y climática (Open-Meteo)
  graph_engine.py     # Topología espacial persistida con autoconexión inteligente (SQLite WAL)
  agents.py           # Orquestadores de recomendación analítica impulsados por IA
  security.py         # Control de acceso, saneamiento y validación criptográfica HMAC
  orchestrator.py     # Pipeline integral de evaluación de zonas de riesgo
api/main.py           # Servicios de API de alta disponibilidad (FastAPI)
tests/                # Suite de pruebas automatizadas de validación lógica y física

```


// By Fernando Silva 
