from fastapi import FastAPI, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from . import crud, schemas
from .database import Base, engine, get_db

# Crée les tables si elles n'existent pas encore (en plus/à la place d'Alembic,
# suffisant pour ce test technique).
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Géofoncier - API Parcelles Cadastrales",
    description="API de gestion de parcelles cadastrales (test technique).",
    version="1.0.0",
)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/parcelles", response_model=schemas.ParcelleFeature, status_code=201, tags=["parcelles"])
def create_parcelle(payload: schemas.ParcelleCreate, db: Session = Depends(get_db)):
    """Crée une parcelle. Rejette les géométries invalides, les doublons d'identifiant,
    et les géométries qui chevauchent une parcelle existante (409)."""
    try:
        parcelle = crud.create_parcelle(db, payload)
    except crud.InvalidGeometry as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except crud.ParcelleAlreadyExists:
        raise HTTPException(
            status_code=409,
            detail="Une parcelle avec cet identifiant (code_insee, prefixe, section, numero) existe déjà.",
        )
    except crud.ParcelleOverlap as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "La géométrie chevauche une ou plusieurs parcelles existantes.",
                "conflicting_ids": exc.conflicting_ids,
            },
        )
    return crud.to_feature(db, parcelle)


@app.get("/parcelles/{parcelle_id}", response_model=schemas.ParcelleFeature, tags=["parcelles"])
def read_parcelle(parcelle_id: int, db: Session = Depends(get_db)):
    parcelle = crud.get_parcelle(db, parcelle_id)
    if parcelle is None:
        raise HTTPException(status_code=404, detail="Parcelle introuvable")
    return crud.to_feature(db, parcelle)


@app.put("/parcelles/{parcelle_id}", response_model=schemas.ParcelleFeature, tags=["parcelles"])
def update_parcelle(parcelle_id: int, payload: schemas.ParcelleUpdate, db: Session = Depends(get_db)):
    try:
        parcelle = crud.update_parcelle(db, parcelle_id, payload)
    except crud.InvalidGeometry as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except crud.ParcelleAlreadyExists:
        raise HTTPException(status_code=409, detail="Cet identifiant est déjà utilisé par une autre parcelle.")
    except crud.ParcelleOverlap as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "La nouvelle géométrie chevauche une ou plusieurs parcelles existantes.",
                "conflicting_ids": exc.conflicting_ids,
            },
        )
    if parcelle is None:
        raise HTTPException(status_code=404, detail="Parcelle introuvable")
    return crud.to_feature(db, parcelle)


@app.delete("/parcelles/{parcelle_id}", status_code=204, tags=["parcelles"])
def delete_parcelle(parcelle_id: int, db: Session = Depends(get_db)):
    deleted = crud.delete_parcelle(db, parcelle_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Parcelle introuvable")
    return None


@app.get("/parcelles", response_model=schemas.ParcelleFeatureCollection, tags=["parcelles"])
def list_parcelles(
    bbox: str = Query(
        ...,
        description="Zone rectangulaire de la carte : 'min_lon,min_lat,max_lon,max_lat'",
        examples=["1.4400,43.6000,1.4600,43.6200"],
    ),
    limit: int = Query(default=500, le=5000),
    db: Session = Depends(get_db),
):
    """Liste les parcelles dont la géométrie tombe dans la zone (bbox) fournie."""
    try:
        min_lon, min_lat, max_lon, max_lat = (float(x) for x in bbox.split(","))
    except ValueError:
        raise HTTPException(
            status_code=400, detail="bbox invalide, format attendu: min_lon,min_lat,max_lon,max_lat"
        )
    if min_lon > max_lon or min_lat > max_lat:
        raise HTTPException(status_code=400, detail="bbox invalide : min > max")

    parcelles = crud.list_parcelles_in_bbox(db, min_lon, min_lat, max_lon, max_lat, limit=limit)
    return {"type": "FeatureCollection", "features": [crud.to_feature(db, p) for p in parcelles]}


@app.post("/parcelles/recherche", response_model=schemas.ParcelleFeatureCollection, tags=["parcelles"])
def search_parcelles_in_zone(payload: schemas.ZoneQuery, db: Session = Depends(get_db)):
    """Variante de recherche par zone acceptant une géométrie GeoJSON arbitraire
    (pas seulement un rectangle), avec test d'intersection géométrique exact."""
    try:
        parcelles = crud.list_parcelles_in_zone(db, payload.geometry.model_dump())
    except crud.InvalidGeometry as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"type": "FeatureCollection", "features": [crud.to_feature(db, p) for p in parcelles]}


@app.get("/parcelles/{parcelle_id}/voisines", response_model=schemas.ParcelleFeatureCollection, tags=["parcelles"])
def read_voisines(parcelle_id: int, db: Session = Depends(get_db)):
    """Renvoie les parcelles mitoyennes (qui partagent une frontière) de la parcelle donnée."""
    voisines = crud.list_voisines(db, parcelle_id)
    if voisines is None:
        raise HTTPException(status_code=404, detail="Parcelle introuvable")
    return {"type": "FeatureCollection", "features": [crud.to_feature(db, p) for p in voisines]}
