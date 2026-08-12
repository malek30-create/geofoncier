from sqlalchemy import Column, Integer, String, Float, UniqueConstraint, Index
from geoalchemy2 import Geometry

from .database import Base


class Parcelle(Base):
    """
    Une parcelle cadastrale.

    Identifiant métier unique : (code_insee, prefixe, section, numero).
    La géométrie est stockée en WGS84 (EPSG:4326), comme le GeoJSON en entrée/sortie.

    La bounding box est calculée et stockée explicitement (min/max lon/lat) au lieu
    de ne compter que sur l'index spatial du champ `geom`, comme demandé dans le sujet :
    "c'est à toi de calculer et stocker sa bounding box pour que le filtre par zone
    continue de fonctionner". Elle sert de pré-filtre rapide (comparaisons numériques
    simples / opérateur PostGIS `&&`) avant, si besoin, un test géométrique exact.
    """

    __tablename__ = "parcelles"

    id = Column(Integer, primary_key=True, index=True)

    code_insee = Column(String(5), nullable=False)
    prefixe = Column(String(3), nullable=False, default="000")
    section = Column(String(2), nullable=False)
    numero = Column(String(4), nullable=False)

    geom = Column(Geometry(geometry_type="POLYGON", srid=4326), nullable=False)

    bbox_min_lon = Column(Float, nullable=False)
    bbox_min_lat = Column(Float, nullable=False)
    bbox_max_lon = Column(Float, nullable=False)
    bbox_max_lat = Column(Float, nullable=False)

    surface_m2 = Column(Float, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "code_insee", "prefixe", "section", "numero", name="uq_parcelle_identifiant"
        ),
        Index("ix_parcelles_geom", "geom", postgresql_using="gist"),
        Index("ix_parcelles_bbox", "bbox_min_lon", "bbox_min_lat", "bbox_max_lon", "bbox_max_lat"),
    )
