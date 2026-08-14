import sqlite3
import math
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "data" / "wildfire_graph.db"


def init_db(db_path: Path = DB_PATH):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS zones (
            zone_id TEXT PRIMARY KEY,
            lat REAL NOT NULL,
            lon REAL NOT NULL,
            elevation_m REAL,
            fuel_model TEXT NOT NULL,
            last_moisture REAL,
            risk_state TEXT DEFAULT 'NORMAL',
            updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS connections (
            source TEXT NOT NULL,
            target TEXT NOT NULL,
            distance_km REAL NOT NULL,
            slope_deg REAL DEFAULT 0,
            PRIMARY KEY (source, target),
            FOREIGN KEY (source) REFERENCES zones(zone_id),
            FOREIGN KEY (target) REFERENCES zones(zone_id)
        );
        CREATE TABLE IF NOT EXISTS fire_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            zone_id TEXT NOT NULL,
            ros_km_h REAL,
            frp_mw REAL,
            source TEXT,
            detected_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sensor_telemetry (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sensor_id TEXT NOT NULL,
            lat REAL NOT NULL,
            lon REAL NOT NULL,
            wind_speed_ms REAL NOT NULL,
            wind_direction_deg REAL NOT NULL,
            relative_humidity_pct REAL NOT NULL,
            temperature_c REAL NOT NULL,
            signature_verified INTEGER NOT NULL,
            received_at TEXT NOT NULL
        );
    """)
    conn.commit()
    conn.close()


@contextmanager
def get_conn(db_path: Path = DB_PATH):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _haversine_km(lat1, lon1, lat2, lon2) -> float:
    """Calcula la distancia real en kilómetros entre dos puntos geográficos."""
    R = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (math.sin(dlat / 2) ** 2 +
         math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) *
         math.sin(dlon / 2) ** 2)
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c


class SpatialGraphEngine:
    """Grafo espacial persistido con autoconexión inteligente de vecinos."""

    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        init_db(db_path)

    def upsert_zone(self, zone_id: str, lat: float, lon: float,
                     fuel_model: str, elevation_m: float = 0.0):
        with get_conn(self.db_path) as conn:
            # 1. Insertar o actualizar la zona
            conn.execute("""
                INSERT INTO zones (zone_id, lat, lon, elevation_m, fuel_model, updated_at)
                VALUES (?, ?, ?, ?, ?, datetime('now'))
                ON CONFLICT(zone_id) DO UPDATE SET
                    lat=excluded.lat, lon=excluded.lon,
                    fuel_model=excluded.fuel_model, updated_at=datetime('now')
            """, (zone_id, lat, lon, elevation_m, fuel_model))

            # 2. Buscar zonas existentes para autoconectar vecinos en un radio razonable (ej. 150 km)
            existing_zones = conn.execute(
                "SELECT zone_id, lat, lon FROM zones WHERE zone_id != ?", (zone_id,)
            ).fetchall()

            for ez in existing_zones:
                dist = _haversine_km(lat, lon, ez["lat"], ez["lon"])
                if dist <= 150.0:  # Si está a menos de 150 km, se establece ruta de corredor seguro bidireccional
                    conn.execute("""
                        INSERT OR REPLACE INTO connections (source, target, distance_km, slope_deg)
                        VALUES (?, ?, ?, ?)
                    """, (zone_id, ez["zone_id"], round(dist, 2), 5.0))
                    
                    conn.execute("""
                        INSERT OR REPLACE INTO connections (source, target, distance_km, slope_deg)
                        VALUES (?, ?, ?, ?)
                    """, (ez["zone_id"], zone_id, round(dist, 2), 5.0))

    def add_connection(self, source: str, target: str, distance_km: float, slope_deg: float = 0.0):
        with get_conn(self.db_path) as conn:
            conn.execute("""
                INSERT OR REPLACE INTO connections (source, target, distance_km, slope_deg)
                VALUES (?, ?, ?, ?)
            """, (source, target, distance_km, slope_deg))

    def get_neighbors(self, zone_id: str) -> list[dict]:
        with get_conn(self.db_path) as conn:
            rows = conn.execute("""
                SELECT c.target, c.distance_km, c.slope_deg, z.fuel_model, z.lat, z.lon
                FROM connections c JOIN zones z ON c.target = z.zone_id
                WHERE c.source = ?
            """, (zone_id,)).fetchall()
        return [dict(r) for r in rows]

    def get_zone(self, zone_id: str) -> dict | None:
        with get_conn(self.db_path) as conn:
            row = conn.execute("SELECT * FROM zones WHERE zone_id=?", (zone_id,)).fetchone()
        return dict(row) if row else None

    def update_risk_state(self, zone_id: str, state: str):
        with get_conn(self.db_path) as conn:
            conn.execute("UPDATE zones SET risk_state=?, updated_at=datetime('now') WHERE zone_id=?",
                         (state, zone_id))

    def log_fire_event(self, zone_id: str, ros_km_h: float, frp_mw: float, source: str):
        with get_conn(self.db_path) as conn:
            conn.execute("""
                INSERT INTO fire_events (zone_id, ros_km_h, frp_mw, source, detected_at)
                VALUES (?, ?, ?, ?, datetime('now'))
            """, (zone_id, ros_km_h, frp_mw, source))

    def all_zones(self) -> list[dict]:
        with get_conn(self.db_path) as conn:
            rows = conn.execute("SELECT * FROM zones").fetchall()
        return [dict(r) for r in rows]

    def log_telemetry(self, sensor_id: str, lat: float, lon: float, wind_speed_ms: float,
                        wind_direction_deg: float, relative_humidity_pct: float,
                        temperature_c: float, signature_verified: bool):
        with get_conn(self.db_path) as conn:
            conn.execute("""
                INSERT INTO sensor_telemetry
                (sensor_id, lat, lon, wind_speed_ms, wind_direction_deg,
                 relative_humidity_pct, temperature_c, signature_verified, received_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
            """, (sensor_id, lat, lon, wind_speed_ms, wind_direction_deg,
                  relative_humidity_pct, temperature_c, int(signature_verified)))

    def latest_telemetry_near(self, lat: float, lon: float, max_age_minutes: int = 30) -> dict | None:
        with get_conn(self.db_path) as conn:
            row = conn.execute("""
                SELECT * FROM sensor_telemetry
                WHERE signature_verified = 1
                  AND received_at >= datetime('now', ?)
                ORDER BY ABS(lat - ?) + ABS(lon - ?), received_at DESC
                LIMIT 1
            """, (f"-{max_age_minutes} minutes", lat, lon)).fetchone()
        return dict(row) if row else None