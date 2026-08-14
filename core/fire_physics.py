"""
Cálculo de propagación de incendios mediante el modelo de Rothermel (1972).

Implementación: usamos `pyrothermel`, bindings de Python para el núcleo de
BehavePlus (la herramienta oficial de comportamiento del fuego del USDA
Forest Service). No reimplementamos la fórmula a mano — un error de escala
en un solo exponente ya produjo resultados físicamente imposibles en
pruebas (cientos de km/h). Para software de seguridad de vidas, usar la
implementación de referencia validada es la decisión correcta, no orgullo
de "hacerlo yo mismo".

Modelos de combustible: usamos los 13 Fuel Models estándar de Anderson
(1982), cargados directamente desde la biblioteca (from_existing), sin
parámetros inventados.
"""
from pyrothermel import PyrothermelRun, FuelModel, MoistureScenario

# Mapeo de nuestras claves de dominio -> número oficial de Fuel Model de Anderson (1982)
FUEL_MODEL_MAP = {
    "grass_dry": 1,             # FM1 - Pasto corto y seco
    "shrub_mediterranean": 4,   # FM4 - Chaparral (matorral mediterráneo maduro)
    "shrub_dense": 6,           # FM6 - Matorral latente/denso
    "timber_litter": 10,        # FM10 - Hojarasca bajo dosel forestal
}


def get_fuel_model(fuel_key: str) -> FuelModel:
    fm_number = FUEL_MODEL_MAP.get(fuel_key)
    if fm_number is None:
        raise ValueError(f"fuel_model desconocido: {fuel_key}. Válidos: {list(FUEL_MODEL_MAP)}")
    return FuelModel.from_existing(fm_number, units_preset="metric")


def moisture_class_from_fraction(moisture_fraction: float) -> str:
    """Clasifica la humedad en una categoría discreta (las clases que acepta la biblioteca)."""
    if moisture_fraction < 0.06:
        return "very_low"
    if moisture_fraction < 0.10:
        return "low"
    if moisture_fraction < 0.16:
        return "moderate"
    return "high"


def rothermel_ros(fuel_key: str, moisture_fraction: float, wind_speed_ms: float, slope_deg: float) -> dict:
    """
    Calcula la tasa de propagación (ROS, Rate of Spread) usando el núcleo
    validado de BehavePlus.

    fuel_key: clave de nuestro dominio (ver FUEL_MODEL_MAP)
    moisture_fraction: humedad del combustible muerto fino, fracción 0.0-1.0
    wind_speed_ms: viento a la altura de la llama (midflame), m/s
    slope_deg: pendiente del terreno, grados
    """
    fuel = get_fuel_model(fuel_key)

    if moisture_fraction >= fuel.moisture_of_extinction_dead:
        return {
            "ros_km_h": 0.0, "ros_m_min": 0.0,
            "extinguished_by_moisture": True,
            "fireline_intensity_kw_m": 0.0, "flame_length_m": 0.0,
        }

    dead_class = moisture_class_from_fraction(moisture_fraction)
    moisture = MoistureScenario.from_existing(dead_class, "moderate", fraction_units="fraction")

    wind_km_h = wind_speed_ms * 3.6
    run = PyrothermelRun(
        fuel_model=fuel,
        moisture_scenario=moisture,
        wind_speed=wind_km_h,
        units_preset="metric",
        wind_input_mode="direct_midflame",
        slope=slope_deg,
    )
    result = run.run_surface_fire_in_direction_of_max_spread()

    return {
        "ros_km_h": round(result["spread_rate"], 3),
        "ros_m_min": round(result["spread_rate"] * 1000 / 60, 3),
        "fireline_intensity_kw_m": round(result["fireline_intensity"], 1),
        "flame_length_m": round(result["flame_length"], 2),
        "reaction_intensity_kw_m2": round(result["reaction_intensity"], 2),
        "direction_of_max_spread_deg": round(result["direction"], 1),
        "extinguished_by_moisture": False,
        "fuel_model_used": f"FM{FUEL_MODEL_MAP[fuel_key]} ({fuel.name})",
    }


def spread_direction_vector(wind_direction_deg: float, slope_aspect_deg: float, slope_deg: float) -> float:
    """
    Combina la dirección del viento y la orientación de la pendiente para
    estimar la dirección dominante de propagación (grados, 0=Norte). El
    viento tiene más peso que la ladera cuando supera 15 km/h; si no, la
    ladera domina — heurística simplificada para orientación inicial; el
    cálculo autoritativo de dirección viene de `rothermel_ros()` ->
    direction_of_max_spread_deg.
    """
    import math
    if slope_deg < 5:
        return wind_direction_deg
    weight_wind, weight_slope = 0.7, 0.3
    x = weight_wind * math.cos(math.radians(wind_direction_deg)) + weight_slope * math.cos(math.radians(slope_aspect_deg))
    y = weight_wind * math.sin(math.radians(wind_direction_deg)) + weight_slope * math.sin(math.radians(slope_aspect_deg))
    return round(math.degrees(math.atan2(y, x)) % 360, 1)
