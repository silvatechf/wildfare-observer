"""
Ingestión de datos reales:
- NASA FIRMS: focos activos de incendio vía satélite (VIIRS/MODIS), API REST gratuita.
  Requiere MAP_KEY gratuita: https://firms.modaps.eosdis.nasa.gov/api/map_key/
- Open-Meteo: viento/humedad, API gratuita sin clave: https://open-meteo.com/
"""
import os
import csv
import io
import httpx
from datetime import datetime, timezone

FIRMS_BASE = "https://firms.modaps.eosdis.nasa.gov/api/area/csv"
OPEN_METEO_BASE = "https://api.open-meteo.com/v1/forecast"


class DataIngestionError(Exception):
    pass


async def fetch_active_fires(
    bbox: tuple[float, float, float, float],
    map_key: str | None = None,
    source: str = "VIIRS_SNPP_NRT",
    days: int = 1,
) -> list[dict]:
    """
    Busca focos activos de incendio vía NASA FIRMS en el bounding box dado.
    bbox = (west, south, east, north) en grados decimales.
    Ej. Andalucía aprox: (-7.5, 36.0, -1.6, 38.8)

    Devuelve una lista de detecciones reales de satélite: lat, lon,
    brightness, confidence, frp (fire radiative power - intensidad del
    fuego en MW).
    """
    map_key = map_key or os.getenv("FIRMS_MAP_KEY")
    if not map_key:
        raise DataIngestionError(
            "Falta FIRMS_MAP_KEY. Obténla gratis en "
            "https://firms.modaps.eosdis.nasa.gov/api/map_key/ y defínela en el .env"
        )

    w, s, e, n = bbox
    url = f"{FIRMS_BASE}/{map_key}/{source}/{w},{s},{e},{n}/{days}"

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            text = resp.text
    except httpx.HTTPError as e:
        raise DataIngestionError(f"Fallo al consultar NASA FIRMS: {e}") from e

    if "Invalid" in text[:200] or "error" in text[:50].lower():
        raise DataIngestionError(f"La API de FIRMS devolvió un error: {text[:200]}")

    reader = csv.DictReader(io.StringIO(text))
    fires = []
    for row in reader:
        try:
            fires.append({
                "lat": float(row["latitude"]),
                "lon": float(row["longitude"]),
                "brightness_k": float(row.get("bright_ti4", row.get("brightness", 0))),
                "confidence": row.get("confidence", "n/a"),
                "frp_mw": float(row.get("frp", 0)),  # Fire Radiative Power
                "acq_date": row.get("acq_date"),
                "acq_time": row.get("acq_time"),
                "satellite": row.get("satellite", source),
            })
        except (KeyError, ValueError):
            continue  # línea malformada, se ignora — no debe tumbar el pipeline

    return fires


async def fetch_weather(lat: float, lon: float) -> dict:
    """
    Busca viento y humedad actuales vía Open-Meteo (gratuito, sin clave).
    Datos esenciales como entrada directa del modelo de Rothermel.
    """
    params = {
        "latitude": lat,
        "longitude": lon,
        "current": "wind_speed_10m,wind_direction_10m,relative_humidity_2m,temperature_2m",
        "wind_speed_unit": "ms",
    }
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(OPEN_METEO_BASE, params=params)
            resp.raise_for_status()
            data = resp.json()
    except httpx.HTTPError as e:
        # Bulkhead: un fallo de red no debe tumbar el servicio con un 500
        # crudo — el orquestador necesita poder informar "datos no
        # disponibles" de forma controlada, nunca inventar el clima ni
        # fallar en silencio.
        raise DataIngestionError(f"Fallo al obtener el clima (Open-Meteo): {e}") from e

    current = data.get("current", {})
    return {
        "wind_speed_ms": current.get("wind_speed_10m"),
        "wind_direction_deg": current.get("wind_direction_10m"),
        "relative_humidity_pct": current.get("relative_humidity_2m"),
        "temperature_c": current.get("temperature_2m"),
        "fetched_at": datetime.now(timezone.utc).isoformat(),
    }


def estimate_fuel_moisture(relative_humidity_pct: float, temperature_c: float) -> float:
    """
    Estimación simplificada de la humedad del combustible fino muerto
    (1-hr fuel moisture) a partir de la humedad relativa y la temperatura,
    basada en la tabla estándar NFDRS (National Fire Danger Rating System).
    Fracción 0.0-1.0.
    """
    # Aproximación NFDRS simplificada (Simard 1968)
    if relative_humidity_pct <= 10:
        emc = 0.03 + 0.0008 * relative_humidity_pct
    elif relative_humidity_pct <= 50:
        emc = 0.032 + 0.00133 * relative_humidity_pct
    else:
        emc = 0.09 + 0.001 * relative_humidity_pct
    # Ajuste leve por temperatura (el combustible se seca más rápido con calor)
    emc -= max(0, (temperature_c - 25)) * 0.0015
    return round(max(0.02, min(emc, 0.35)), 4)
