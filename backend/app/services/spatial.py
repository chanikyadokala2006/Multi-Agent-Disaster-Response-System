"""Location questions answered by PostGIS on PostgreSQL, and in Python on SQLite."""
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models.tables import Disaster, Hospital, Shelter
from app.services.geo import in_flood, km


def _postgis(db: Session) -> bool:
    return db.get_bind().dialect.name == "postgresql"


def flooded_ids(db: Session, table: type[Hospital] | type[Shelter]) -> set[int]:
    """Facilities inside any active disaster zone."""
    if _postgis(db):
        db.flush()
        return set(db.scalars(text(
            f"SELECT f.id FROM {table.__tablename__} f WHERE EXISTS (SELECT 1 FROM disasters d WHERE d.status = 'ACTIVE' "
            "AND ST_DWithin(f.location, d.location, d.radius_km * 1000, false))")))
    zones = [{"lat": d.lat, "lon": d.lon, "radius_km": d.radius_km}
             for d in db.scalars(select(Disaster).where(Disaster.status == "ACTIVE"))]
    return {f.id for f in db.scalars(select(table)) if in_flood((f.lat, f.lon), zones)}


def nearest_disaster_id(db: Session, lat: float, lon: float) -> int | None:
    if _postgis(db):
        return db.scalar(text("SELECT id FROM disasters WHERE status = 'ACTIVE' ORDER BY location <-> "
                              "ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography LIMIT 1"), {"lat": lat, "lon": lon})
    active = db.scalars(select(Disaster).where(Disaster.status == "ACTIVE")).all()
    nearest = min(active, key=lambda d: km((lat, lon), (d.lat, d.lon)), default=None)
    return nearest and nearest.id
