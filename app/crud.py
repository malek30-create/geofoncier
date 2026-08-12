import json

from geoalchemy2.functions import (
    ST_GeomFromGeoJSON,
    ST_AsGeoJSON,
    ST_Intersects,
    ST_Touches,
    ST_Area,
    ST_Transform,
    ST_MakeEnvelope,
    ST_IsValid,
)
from shapely.geometry import shape
from sqlalchemy import select, and_, or_
from sqlalchemy.orm import Session

from . import models, schemas

# EPSG:2154 = RGF93 / Lambert-93, projection officielle française en mètres.
# On l'utilise pour calculer une surface exacte (ST_Area sur du 4326 donnerait
# un résultat en degrés carrés, ce qui n'a pas de sens).
SRID_METRIC = 2154


class ParcelleAlreadyExists(Exception):
    pass


class ParcelleOverlap(Exception):
    def __init__(self, conflicting_ids: list[int]):
        self.conflicting_ids = conflicting_ids
        super().__init__(f"Chevauchement avec les parcelles {conflicting_ids}")


class InvalidGeometry(Exception):
    pass


def _clean_geojson(geometry_geojson: dict) -> dict:
    """Ne garde que type/coordinates (geojson-pydantic ajoute un champ bbox=None
    au dump, qu'on préfère ne pas envoyer tel quel à ST_GeomFromGeoJSON)."""
    return {"type": geometry_geojson["type"], "coordinates": geometry_geojson["coordinates"]}


def _geojson_geom_column(geometry_geojson: dict):
    """Construit une expression géométrique PostGIS (SRID 4326) à partir d'un dict GeoJSON."""
    return ST_GeomFromGeoJSON(json.dumps(_clean_geojson(geometry_geojson)))


def _validate_geometry(geometry_geojson: dict) -> None:
    """Validation géométrique côté Python (rapide, avant d'aller en base) via shapely."""
    try:
        geom = shape(geometry_geojson)
    except Exception as exc:
        raise InvalidGeometry(f"Géométrie GeoJSON invalide : {exc}") from exc

    if geom.geom_type != "Polygon":
        raise InvalidGeometry("Seules les géométries de type Polygon sont acceptées")

    if not geom.is_valid:
        raise InvalidGeometry(f"Géométrie invalide (auto-intersection ?) : {geom.explain_validity() if hasattr(geom, 'explain_validity') else ''}")


def _find_overlapping(db: Session, geometry_geojson: dict, exclude_id: int | None = None) -> list[int]:
    """
    Renvoie les ids des parcelles existantes qui *chevauchent* (se recouvrent avec)
    la géométrie donnée.

    Deux parcelles qui ne font que se toucher par une frontière commune (mitoyennes)
    ne comptent pas comme un chevauchement : on rejette donc uniquement les cas où
    il y a une intersection ET que ce n'est pas un simple contact de frontière
    (ST_Intersects AND NOT ST_Touches couvre à la fois le recouvrement partiel et
    le cas où une géométrie en contient/chevauche une autre).
    """
    new_geom = _geojson_geom_column(geometry_geojson)

    query = select(models.Parcelle.id).where(
        and_(
            ST_Intersects(models.Parcelle.geom, new_geom),
            ~ST_Touches(models.Parcelle.geom, new_geom),
        )
    )
    if exclude_id is not None:
        query = query.where(models.Parcelle.id != exclude_id)

    return [row[0] for row in db.execute(query).all()]


def _compute_surface_m2(db: Session, geometry_geojson: dict) -> float:
    geom = _geojson_geom_column(geometry_geojson)
    result = db.execute(select(ST_Area(ST_Transform(geom, SRID_METRIC)))).scalar()
    return float(result)


def _bbox_from_geometry(geometry_geojson: dict) -> tuple[float, float, float, float]:
    geom = shape(geometry_geojson)
    return geom.bounds  # (min_lon, min_lat, max_lon, max_lat)


def get_parcelle(db: Session, parcelle_id: int) -> models.Parcelle | None:
    return db.get(models.Parcelle, parcelle_id)


def get_parcelle_by_identifiant(
    db: Session, code_insee: str, prefixe: str, section: str, numero: str
) -> models.Parcelle | None:
    stmt = select(models.Parcelle).where(
        and_(
            models.Parcelle.code_insee == code_insee,
            models.Parcelle.prefixe == prefixe,
            models.Parcelle.section == section,
            models.Parcelle.numero == numero,
        )
    )
    return db.execute(stmt).scalar_one_or_none()


def create_parcelle(db: Session, payload: schemas.ParcelleCreate) -> models.Parcelle:
    geometry_dict = payload.geometry.model_dump()

    _validate_geometry(geometry_dict)

    if get_parcelle_by_identifiant(db, payload.code_insee, payload.prefixe, payload.section, payload.numero):
        raise ParcelleAlreadyExists()

    conflicting = _find_overlapping(db, geometry_dict)
    if conflicting:
        raise ParcelleOverlap(conflicting)

    min_lon, min_lat, max_lon, max_lat = _bbox_from_geometry(geometry_dict)
    surface = _compute_surface_m2(db, geometry_dict)

    parcelle = models.Parcelle(
        code_insee=payload.code_insee,
        prefixe=payload.prefixe,
        section=payload.section,
        numero=payload.numero,
        geom=_geojson_geom_column(geometry_dict),
        bbox_min_lon=min_lon,
        bbox_min_lat=min_lat,
        bbox_max_lon=max_lon,
        bbox_max_lat=max_lat,
        surface_m2=surface,
    )
    db.add(parcelle)
    db.commit()
    db.refresh(parcelle)
    return parcelle


def update_parcelle(db: Session, parcelle_id: int, payload: schemas.ParcelleUpdate) -> models.Parcelle | None:
    parcelle = get_parcelle(db, parcelle_id)
    if parcelle is None:
        return None

    if payload.geometry is not None:
        geometry_dict = payload.geometry.model_dump()
        _validate_geometry(geometry_dict)

        conflicting = _find_overlapping(db, geometry_dict, exclude_id=parcelle_id)
        if conflicting:
            raise ParcelleOverlap(conflicting)

        min_lon, min_lat, max_lon, max_lat = _bbox_from_geometry(geometry_dict)
        parcelle.geom = _geojson_geom_column(geometry_dict)
        parcelle.bbox_min_lon = min_lon
        parcelle.bbox_min_lat = min_lat
        parcelle.bbox_max_lon = max_lon
        parcelle.bbox_max_lat = max_lat
        parcelle.surface_m2 = _compute_surface_m2(db, geometry_dict)

    for field in ("code_insee", "prefixe", "section", "numero"):
        value = getattr(payload, field)
        if value is not None:
            setattr(parcelle, field, value)

    # Si l'identifiant métier change, vérifier qu'on ne crée pas de doublon.
    existing = get_parcelle_by_identifiant(
        db, parcelle.code_insee, parcelle.prefixe, parcelle.section, parcelle.numero
    )
    if existing is not None and existing.id != parcelle.id:
        db.rollback()
        raise ParcelleAlreadyExists()

    db.commit()
    db.refresh(parcelle)
    return parcelle


def delete_parcelle(db: Session, parcelle_id: int) -> bool:
    parcelle = get_parcelle(db, parcelle_id)
    if parcelle is None:
        return False
    db.delete(parcelle)
    db.commit()
    return True


def list_parcelles_in_bbox(
    db: Session, min_lon: float, min_lat: float, max_lon: float, max_lat: float, limit: int = 500
) -> list[models.Parcelle]:
    """
    Liste les parcelles visibles dans une zone rectangulaire (viewport carte).

    Filtre sur les colonnes bbox stockées (comparaisons numériques simples,
    indexées) plutôt que de recalculer une intersection géométrique complète :
    c'est l'usage typique attendu pour un rafraîchissement de carte au pan/zoom.
    """
    stmt = (
        select(models.Parcelle)
        .where(
            and_(
                models.Parcelle.bbox_min_lon <= max_lon,
                models.Parcelle.bbox_max_lon >= min_lon,
                models.Parcelle.bbox_min_lat <= max_lat,
                models.Parcelle.bbox_max_lat >= min_lat,
            )
        )
        .limit(limit)
    )
    return list(db.execute(stmt).scalars().all())


def list_parcelles_in_zone(db: Session, geometry_geojson: dict, limit: int = 500) -> list[models.Parcelle]:
    """
    Liste les parcelles dont la géométrie intersecte une zone polygonale arbitraire
    (contrairement à list_parcelles_in_bbox, ceci teste la géométrie exacte, pas
    seulement la bbox — utile pour une zone non rectangulaire).
    """
    _validate_geometry(geometry_geojson)
    zone_geom = _geojson_geom_column(geometry_geojson)
    stmt = (
        select(models.Parcelle)
        .where(ST_Intersects(models.Parcelle.geom, zone_geom))
        .limit(limit)
    )
    return list(db.execute(stmt).scalars().all())


def list_voisines(db: Session, parcelle_id: int) -> list[models.Parcelle] | None:
    """Parcelles mitoyennes : celles qui partagent une frontière (ST_Touches) avec la parcelle donnée."""
    parcelle = get_parcelle(db, parcelle_id)
    if parcelle is None:
        return None

    stmt = select(models.Parcelle).where(
        and_(
            ST_Touches(models.Parcelle.geom, parcelle.geom),
            models.Parcelle.id != parcelle_id,
        )
    )
    return list(db.execute(stmt).scalars().all())


def to_feature(db: Session, parcelle: models.Parcelle) -> dict:
    """Sérialise une Parcelle SQLAlchemy en Feature GeoJSON (dict prêt pour la réponse)."""
    geojson_str = db.execute(select(ST_AsGeoJSON(parcelle.geom))).scalar()
    geometry = json.loads(geojson_str)
    return {
        "type": "Feature",
        "geometry": geometry,
        "properties": {
            "id": parcelle.id,
            "code_insee": parcelle.code_insee,
            "prefixe": parcelle.prefixe,
            "section": parcelle.section,
            "numero": parcelle.numero,
            "surface_m2": round(parcelle.surface_m2, 2),
            "bbox": [
                parcelle.bbox_min_lon,
                parcelle.bbox_min_lat,
                parcelle.bbox_max_lon,
                parcelle.bbox_max_lat,
            ],
        },
    }
