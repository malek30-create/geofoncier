"""
Charge parcelles.csv dans la table `parcelles`.

Usage :
    python -m app.import_csv [chemin_vers_csv]

Le CSV fournit déjà geojson, bbox (min/max lon/lat) et surface_m2 pour chaque
parcelle existante : pas besoin de les recalculer, on les insère tels quels
(le recalcul à la volée n'a lieu que pour les parcelles créées via l'API).
"""
import csv
import sys

from sqlalchemy import text

from .database import engine

DEFAULT_CSV_PATH = "parcelles.csv"
BATCH_SIZE = 500

INSERT_SQL = text(
    """
    INSERT INTO parcelles
        (code_insee, prefixe, section, numero, geom,
         bbox_min_lon, bbox_min_lat, bbox_max_lon, bbox_max_lat, surface_m2)
    VALUES
        (:code_insee, :prefixe, :section, :numero, ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326),
         :min_lon, :min_lat, :max_lon, :max_lat, :surface_m2)
    ON CONFLICT ON CONSTRAINT uq_parcelle_identifiant DO NOTHING
    """
)


def load_rows(csv_path: str):
    with open(csv_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            yield {
                "code_insee": row["code_insee"],
                "prefixe": row["prefixe"] or "000",
                "section": row["section"],
                "numero": row["numero"],
                "geojson": row["geojson"],
                "min_lon": float(row["min_lon"]),
                "min_lat": float(row["min_lat"]),
                "max_lon": float(row["max_lon"]),
                "max_lat": float(row["max_lat"]),
                "surface_m2": float(row["surface_m2"]),
            }


def main(csv_path: str = DEFAULT_CSV_PATH):
    batch = []
    total = 0

    with engine.begin() as conn:
        for params in load_rows(csv_path):
            batch.append(params)
            if len(batch) >= BATCH_SIZE:
                conn.execute(INSERT_SQL, batch)
                total += len(batch)
                print(f"  ... {total} parcelles importées")
                batch = []
        if batch:
            conn.execute(INSERT_SQL, batch)
            total += len(batch)

    print(f"Import terminé : {total} parcelles traitées.")


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_CSV_PATH
    main(path)
