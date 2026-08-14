"""API FastAPI - Wildfire Guardian. Apoyo a la decisión, no decisión autónoma."""
import os
import sys
import json
import secrets
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from fastapi import FastAPI, HTTPException, Depends, Header, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.templating import Jinja2Templates
from dotenv import load_dotenv

from core.graph_engine import SpatialGraphEngine
from core.orchestrator import WildfireOrchestrator
from core.security import (
    ZoneCreateRequest, TelemetryReading,
    verify_sensor_signature, get_sensor_secret, canonical_telemetry_bytes,
)

load_dotenv()

app = FastAPI(
    title="Wildfire Guardian API",
    description="Herramienta de apoyo a la decisión para incendios forestales. "
                 "Todas las salidas son RECOMENDACIONES — la decisión final siempre es humana.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("ALLOWED_ORIGINS", "http://localhost:3000").split(","),
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

engine = SpatialGraphEngine()
orchestrator = WildfireOrchestrator(engine)
templates = Jinja2Templates(directory=str(Path(__file__).parent.parent / "static"))


async def require_api_key(x_api_key: str = Header(default=None)):
    """
    Autenticación por API key (comparación en tiempo constante para evitar
    ataques de temporización). Los endpoints de LECTURA (GET) quedan
    abiertos para su consumo por paneles/apps de emergencia; los endpoints
    de ESCRITURA (POST, que modifican el estado del grafo) requieren clave
    — evita que cualquiera en la red inyecte zonas falsas que distorsionen
    las recomendaciones de evacuación.
    """
    expected = os.getenv("API_KEY")
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="API_KEY no configurada en el servidor. Defínela en el .env antes de aceptar escrituras."
        )
    if not x_api_key or not secrets.compare_digest(x_api_key, expected):
        raise HTTPException(status_code=401, detail="X-API-Key ausente o inválida")
    return True


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/")
async def dashboard(request: Request):
    """
    Sirve el panel visual (mapa + resultados) en la misma raíz de la API.

    Nota de seguridad: la API_KEY se inyecta aquí, en el servidor, leída del
    .env — el humano nunca la ve ni la pega en un campo de texto. Esto es
    seguro SOLO porque el panel y la API corren en el mismo servidor de
    confianza (uso local o en una red privada del propio equipo). Si algún
    día este panel se expone en internet público, este patrón deja de ser
    seguro (cualquiera que cargue la página vería la clave en el código
    fuente) y hay que sustituirlo por autenticación real de usuario
    (login con sesión, OAuth, etc.).
    """
    api_key = os.getenv("API_KEY", "")
    # json.dumps escapa correctamente comillas/backslashes para insertar
    # de forma segura como literal dentro del <script> del template.
    return templates.TemplateResponse(
        "dashboard.html", {"request": request, "api_key_json": json.dumps(api_key)}
    )


@app.get("/zones")
async def list_zones():
    """Lista todas las zonas registradas — usado por el panel visual para dibujar el mapa."""
    return {"zones": engine.all_zones()}


@app.post("/zones")
async def create_zone(req: ZoneCreateRequest, _auth: bool = Depends(require_api_key)):
    """Registra/actualiza una zona geográfica. Requiere X-API-Key. Entrada validada vía Pydantic."""
    engine.upsert_zone(req.zone_id, req.lat, req.lon, req.fuel_model, req.elevation_m)
    return {"status": "creado", "zone_id": req.zone_id}


@app.get("/zones/{zone_id}/assess")
async def assess_zone(zone_id: str):
    """Evalúa la propagación del fuego en la zona usando clima real + Rothermel."""
    result = await orchestrator.assess_zone(zone_id)
    if result.get("status") == "not_found":
        raise HTTPException(status_code=404, detail=result["error"])
    if result.get("status") == "weather_unavailable":
        raise HTTPException(status_code=503, detail=result["error"])
    return result


@app.get("/zones/{zone_id}/full-assessment")
async def full_assessment(zone_id: str):
    """Pipeline completo: zona + vecinas + recomendación de evacuación (requiere aprobación humana)."""
    result = await orchestrator.full_zone_pipeline(zone_id)
    if result.get("status") == "not_found":
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@app.get("/region/satellite-scan")
async def region_satellite_scan(west: float, south: float, east: float, north: float):
    """
    Barrido de región vía NASA FIRMS (satélite real). Requiere FIRMS_MAP_KEY en el .env.
    Ejemplo Andalucía: west=-7.5&south=36.0&east=-1.6&north=38.8
    """
    result = await orchestrator.assess_region_with_satellite((west, south, east, north))
    return result


@app.post("/telemetry")
async def ingest_telemetry(request: Request):
    """
    Ingestión de lectura de sensor IoT de campo. Verifica la firma
    HMAC-SHA256 contra la clave precompartida del sensor (SENSOR_SECRET_<ID>
    en el .env) ANTES de aceptar el payload como confiable.

    Las lecturas sin firma válida se registran para auditoría pero se
    marcan signature_verified=0 y NUNCA entran en el cálculo de
    propagación — un sensor comprometido no puede manipular la
    recomendación de ruta.
    """
    raw_body = await request.body()
    try:
        reading = TelemetryReading.model_validate_json(raw_body)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Payload inválido: {e}")

    sensor_secret = get_sensor_secret(reading.sensor_id)
    canonical = canonical_telemetry_bytes(
        reading.sensor_id, reading.lat, reading.lon, reading.wind_speed_ms,
        reading.wind_direction_deg, reading.relative_humidity_pct, reading.temperature_c,
    )
    verified = verify_sensor_signature(canonical, reading.signature, sensor_secret) if sensor_secret else False

    if not verified:
        # Se registra para auditoría (detectar sensor comprometido/mal
        # configurado) pero no se confía en el dato. Nunca falla en
        # silencio sin avisar al operador.
        engine.log_telemetry(
            reading.sensor_id, reading.lat, reading.lon, reading.wind_speed_ms,
            reading.wind_direction_deg, reading.relative_humidity_pct,
            reading.temperature_c, signature_verified=False,
        )
        raise HTTPException(
            status_code=401,
            detail="Firma HMAC inválida o ausente. La lectura quedó registrada para "
                   "auditoría pero NO se usó en los cálculos de propagación."
        )

    engine.log_telemetry(
        reading.sensor_id, reading.lat, reading.lon, reading.wind_speed_ms,
        reading.wind_direction_deg, reading.relative_humidity_pct,
        reading.temperature_c, signature_verified=True,
    )
    return {"status": "aceptado", "sensor_id": reading.sensor_id, "signature_verified": True}
