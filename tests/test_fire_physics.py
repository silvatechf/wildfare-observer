"""
Pruebas de sanidad física — validan el comportamiento esperado Y una
magnitud plausible (ROS de incendio de superficie real: normalmente
0.1-10 km/h, rara vez por encima de 15 km/h incluso en condiciones
extremas de viento).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from core.fire_physics import rothermel_ros, FUEL_MODEL_MAP


def test_higher_wind_increases_spread_rate():
    low = rothermel_ros("shrub_mediterranean", moisture_fraction=0.08, wind_speed_ms=2, slope_deg=10)
    high = rothermel_ros("shrub_mediterranean", moisture_fraction=0.08, wind_speed_ms=15, slope_deg=10)
    assert high["ros_km_h"] > low["ros_km_h"]


def test_moisture_above_extinction_stops_fire():
    # FM4 (chaparral) Mx = 0.20
    result = rothermel_ros("shrub_mediterranean", moisture_fraction=0.25, wind_speed_ms=10, slope_deg=0)
    assert result["extinguished_by_moisture"] is True
    assert result["ros_km_h"] == 0.0


def test_steeper_slope_increases_spread():
    flat = rothermel_ros("shrub_dense", moisture_fraction=0.08, wind_speed_ms=5, slope_deg=0)
    steep = rothermel_ros("shrub_dense", moisture_fraction=0.08, wind_speed_ms=5, slope_deg=30)
    assert steep["ros_km_h"] > flat["ros_km_h"]


def test_ros_catches_gross_scale_errors():
    """
    Guarda de seguridad contra un error GROSERO de unidad/escala (el fallo
    real ya detectado en este proyecto: una implementación manual llegó a
    798 km/h, algo imposible incluso para el combustible más rápido en
    viento extremo).

    NO valida la magnitud exacta — eso requiere comparar con registros
    reales de incendios (p. ej. informes post-incidente de EFFIS/Copernicus)
    antes de confiar operativamente en los números absolutos. Ver README,
    sección "Limitaciones conocidas".
    """
    for fuel_key in FUEL_MODEL_MAP:
        result = rothermel_ros(fuel_key, moisture_fraction=0.06, wind_speed_ms=20, slope_deg=30)
        assert 0 <= result["ros_km_h"] < 150, f"{fuel_key}: ROS={result['ros_km_h']}km/h sugiere error de escala"


def test_all_fuel_models_load_correctly():
    for fuel_key in FUEL_MODEL_MAP:
        result = rothermel_ros(fuel_key, moisture_fraction=0.08, wind_speed_ms=5, slope_deg=10)
        assert result["ros_km_h"] >= 0
        assert "fuel_model_used" in result


def test_no_negative_ros():
    for fuel_key in FUEL_MODEL_MAP:
        result = rothermel_ros(fuel_key, moisture_fraction=0.05, wind_speed_ms=0, slope_deg=0)
        assert result["ros_km_h"] >= 0
