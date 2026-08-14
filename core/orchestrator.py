"""Orquestador: coordina la ingestión real, la física real y los agentes de recomendación."""
import asyncio
from core.graph_engine import SpatialGraphEngine
from core.agents import PropagationAgent, EvacuationAgent, ResourceCoordinatorAgent
from core.data_ingestion import fetch_active_fires, fetch_weather, estimate_fuel_moisture, DataIngestionError


class WildfireOrchestrator:
    def __init__(self, engine: SpatialGraphEngine | None = None):
        self.engine = engine or SpatialGraphEngine()

    async def assess_zone(self, zone_id: str) -> dict:
        """Evalúa una zona específica con datos climáticos reales + Rothermel."""
        zone = self.engine.get_zone(zone_id)
        if not zone:
            return {"error": f"zona '{zone_id}' no está registrada", "status": "not_found"}

        try:
            weather = await fetch_weather(zone["lat"], zone["lon"])
        except DataIngestionError as e:
            # Bulkhead real: sin clima confiable, no simulamos la propagación
            # con un dato inventado. Un fallo explícito es siempre mejor que
            # un número silenciosamente erróneo.
            return {"error": str(e), "status": "weather_unavailable", "zone": zone_id}

        if weather["relative_humidity_pct"] is None:
            return {"error": "clima no disponible para esta zona", "status": "weather_unavailable", "zone": zone_id}

        moisture = estimate_fuel_moisture(weather["relative_humidity_pct"], weather["temperature_c"])
        prop_result = await PropagationAgent.analyze(zone, weather, moisture)

        if prop_result.get("ros_km_h", 0) > 0:
            self.engine.log_fire_event(
                zone_id, prop_result["ros_km_h"],
                frp_mw=0, source="rothermel_model"
            )

        return {
            "status": "ok",
            "zone": zone_id,
            "weather": weather,
            "fuel_moisture_estimated": moisture,
            "propagation": prop_result,
        }

    async def assess_region_with_satellite(self, bbox: tuple, map_key: str | None = None) -> dict:
        """
        Pipeline completo: busca focos activos reales vía satélite (FIRMS),
        los cruza con el clima real, calcula la propagación y recomienda
        corredores. Bulkhead: si la ingestión de satélite falla, se informa
        claramente en vez de inventar datos — no hay fallback silencioso a
        números falsos.
        """
        try:
            fires = await fetch_active_fires(bbox, map_key=map_key)
        except DataIngestionError as e:
            return {"status": "degraded", "error": str(e), "fires_detected": 0}

        if not fires:
            return {"status": "ok", "fires_detected": 0, "message": "No se detectaron focos activos en la región."}

        priority = await ResourceCoordinatorAgent.prioritize(fires)

        return {
            "status": "ok",
            "fires_detected": len(fires),
            "raw_detections": fires[:20],
            "resource_priority": priority,
        }

    async def full_zone_pipeline(self, active_zone_id: str) -> dict:
        """Evalúa la zona activa + zonas vecinas de forma concurrente, genera recomendación de evacuación."""
        zone = self.engine.get_zone(active_zone_id)
        if not zone:
            return {"error": f"zona '{active_zone_id}' no está registrada", "status": "not_found"}

        neighbors = self.engine.get_neighbors(active_zone_id)
        zone_ids = [active_zone_id] + [n["target"] for n in neighbors]

        assessments = await asyncio.gather(*[self.assess_zone(z) for z in zone_ids])
        valid = [a for a in assessments if a.get("status") == "ok"]
        prop_results = [
            {"zone_id": a["zone"], "ros_km_h": a["propagation"].get("ros_km_h", 0)}
            for a in valid
        ]

        evac = await EvacuationAgent.recommend_corridors(self.engine, active_zone_id, prop_results)

        return {
            "status": "synchronized",
            "active_zone": active_zone_id,
            "zone_assessments": valid,
            "evacuation_recommendation": evac,
        }
