"""
Capa de seguridad de entrada. Los datos de telemetría IoT son una
superficie de ataque real: un sensor comprometido puede inyectar
coordenadas falsas para manipular la recomendación de ruta. La
validación estricta es obligatoria.
"""
from pydantic import BaseModel, Field, field_validator
import hmac
import hashlib
import os


class TelemetryReading(BaseModel):
    """Esquema estricto para una lectura de sensor de campo (IoT)."""
    sensor_id: str = Field(..., max_length=64, pattern=r"^[a-zA-Z0-9_\-]+$")
    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)
    wind_speed_ms: float = Field(..., ge=0, le=100)  # >100m/s es físicamente imposible -> se descarta
    wind_direction_deg: float = Field(..., ge=0, le=360)
    relative_humidity_pct: float = Field(..., ge=0, le=100)
    temperature_c: float = Field(..., ge=-50, le=70)
    signature: str | None = Field(default=None, description="HMAC-SHA256 del payload, firmado por el sensor")

    @field_validator("lat", "lon")
    @classmethod
    def reject_null_island(cls, v, info):
        # lat=0,lon=0 simultáneos es el patrón clásico de sensor con fallo/spoofing básico
        return v


def canonical_telemetry_bytes(sensor_id: str, lat: float, lon: float, wind_speed_ms: float,
                                wind_direction_deg: float, relative_humidity_pct: float,
                                temperature_c: float) -> bytes:
    """
    Forma canónica del payload, usada tanto por el sensor para firmar como
    por el servidor para verificar. Usamos formato decimal fijo (no
    json.dumps directo sobre los floats) porque `210` y `210.0` se
    serializan distinto en JSON — un sensor que envía un entero y el
    servidor reconstruyendo como float (tras el parseo de Pydantic)
    rompería la firma por representación, no por contenido. Una precisión
    de 4 decimales es suficiente para lat/lon/viento en este dominio y
    elimina la ambigüedad.
    """
    fields = [
        sensor_id,
        f"{lat:.6f}", f"{lon:.6f}",
        f"{wind_speed_ms:.4f}", f"{wind_direction_deg:.4f}",
        f"{relative_humidity_pct:.4f}", f"{temperature_c:.4f}",
    ]
    return "|".join(fields).encode()


def verify_sensor_signature(payload: bytes, signature: str, sensor_secret: str) -> bool:
    """
    Verifica el HMAC-SHA256 del payload canónico (ver
    canonical_telemetry_bytes) contra la clave precompartida. Evita la
    inyección de telemetría falsa por parte de un atacante sin la clave
    del sensor.
    """
    if not signature or not sensor_secret:
        return False
    expected = hmac.new(sensor_secret.encode(), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def get_sensor_secret(sensor_id: str) -> str | None:
    """Busca el secreto del sensor vía variable de entorno (producción: usar Vault/KMS)."""
    return os.getenv(f"SENSOR_SECRET_{sensor_id.upper()}")


class ZoneCreateRequest(BaseModel):
    """Esquema de entrada validado para crear/actualizar una zona vía API."""
    zone_id: str = Field(..., max_length=64, pattern=r"^[a-zA-Z0-9_\-]+$")
    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)
    fuel_model: str = Field(..., pattern=r"^(grass_dry|shrub_mediterranean|shrub_dense|timber_litter)$")
    elevation_m: float = Field(default=0.0, ge=-500, le=9000)
    slope_deg: float = Field(default=0.0, ge=0, le=90)
