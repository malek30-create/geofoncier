from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator
from geojson_pydantic import Polygon


class ParcelleCreate(BaseModel):
    code_insee: str = Field(..., min_length=5, max_length=5)
    prefixe: str = Field(default="000", max_length=3)
    section: str = Field(..., min_length=1, max_length=2)
    numero: str = Field(..., min_length=1, max_length=4)
    geometry: Polygon

    @field_validator("code_insee")
    @classmethod
    def code_insee_numeric(cls, v: str) -> str:
        if not v.isdigit():
            raise ValueError("code_insee doit être composé de chiffres")
        return v


class ParcelleUpdate(BaseModel):
    """Tous les champs sont optionnels : mise à jour partielle (PATCH-like via PUT)."""

    code_insee: Optional[str] = Field(default=None, min_length=5, max_length=5)
    prefixe: Optional[str] = Field(default=None, max_length=3)
    section: Optional[str] = Field(default=None, min_length=1, max_length=2)
    numero: Optional[str] = Field(default=None, min_length=1, max_length=4)
    geometry: Optional[Polygon] = None


class ParcelleProperties(BaseModel):
    id: int
    code_insee: str
    prefixe: str
    section: str
    numero: str
    surface_m2: float
    bbox: list[float]


class ParcelleFeature(BaseModel):
    """Une parcelle représentée comme une Feature GeoJSON."""

    type: Literal["Feature"] = "Feature"
    geometry: Polygon
    properties: ParcelleProperties


class ParcelleFeatureCollection(BaseModel):
    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[ParcelleFeature]


class ZoneQuery(BaseModel):
    """Zone de recherche arbitraire (polygone) pour POST /parcelles/recherche."""

    geometry: Polygon
