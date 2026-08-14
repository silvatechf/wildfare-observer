"""
Agentes de decisión. A diferencia de la v1: ningún número está inventado —
todo se deriva del modelo de Rothermel + datos reales de satélite/clima.

IMPORTANTE (seguridad operativa): estos agentes producen RECOMENDACIONES
con nivel de confianza, nunca "órdenes" autónomas. La decisión final de
evacuación siempre es humana (protección civil). Esto es intencional —
los sistemas de decisión crítica (aviación, salud) siguen el mismo
principio de "apoyo a la decisión", no la sustitución del humano.
"""
import asyncio
from core.fire_physics import rothermel_ros, spread_direction_vector, FUEL_MODEL_MAP
from core.graph_engine import SpatialGraphEngine


class PropagationAgent:
    """Calcula el ROS real vía Rothermel (núcleo BehavePlus) para una zona, usando datos en vivo."""

    @staticmethod
    async def analyze(zone: dict, weather: dict, moisture_fraction: float) -> dict:
        await asyncio.sleep(0)  # punto de suspensión para concurrencia real
        if zone["fuel_model"] not in FUEL_MODEL_MAP:
            return {"agent": "PropagationAgent", "error": f"fuel_model desconocido: {zone['fuel_model']}"}

        result = rothermel_ros(
            fuel_key=zone["fuel_model"],
            moisture_fraction=moisture_fraction,
            wind_speed_ms=weather["wind_speed_ms"] or 0,
            slope_deg=zone.get("slope_deg", 0),
        )
        # la dirección autoritativa viene del propio Rothermel
        # (direction_of_max_spread_deg); usamos el heurístico solo como
        # respaldo si el viento está calmo
        direction = result.get("direction_of_max_spread_deg")
        if direction is None:
            direction = spread_direction_vector(
                wind_direction_deg=weather["wind_direction_deg"] or 0,
                slope_aspect_deg=zone.get("slope_aspect_deg", 0),
                slope_deg=zone.get("slope_deg", 0),
            )
        return {
            "agent": "PropagationAgent",
            "zone_id": zone["zone_id"],
            **result,
            "spread_direction_deg": direction,
            "confidence": "high" if not result.get("extinguished_by_moisture") else "n/a",
        }


class EvacuationAgent:
    """Recomienda corredores seguros según el ROS calculado — nunca 'ordena'."""

    @staticmethod
    async def recommend_corridors(engine: SpatialGraphEngine, active_zone_id: str,
                                   propagation_results: list[dict]) -> dict:
        await asyncio.sleep(0)
        neighbors = engine.get_neighbors(active_zone_id)
        danger_zone_ids = {r["zone_id"] for r in propagation_results if r.get("ros_km_h", 0) > 1.0}

        safe = [n for n in neighbors if n["target"] not in danger_zone_ids]
        risky = [n for n in neighbors if n["target"] in danger_zone_ids]

        return {
            "agent": "EvacuationAgent",
            "type": "RECOMENDACION",  # explícito: no es una orden autónoma
            "requires_human_approval": True,
            "recommended_safe_corridors": [s["target"] for s in safe],
            "avoid_corridors": [r["target"] for r in risky],
            "basis": "ROS calculado vía Rothermel > 1.0 km/h clasificado como zona de riesgo activo",
        }


class ResourceCoordinatorAgent:
    """Prioriza zonas para la asignación de recursos según el FRP (intensidad real del satélite)."""

    @staticmethod
    async def prioritize(fire_detections: list[dict]) -> dict:
        await asyncio.sleep(0)
        ranked = sorted(fire_detections, key=lambda f: f.get("frp_mw", 0), reverse=True)
        return {
            "agent": "ResourceCoordinatorAgent",
            "type": "RECOMENDACION",
            "priority_order": [
                {"lat": f["lat"], "lon": f["lon"], "frp_mw": f["frp_mw"], "confidence": f["confidence"]}
                for f in ranked[:10]
            ],
            "basis": "Ordenado por Fire Radiative Power (FRP) — intensidad real medida vía satélite VIIRS",
        }
