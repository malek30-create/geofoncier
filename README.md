# Géofoncier — API de gestion de parcelles cadastrales

API REST (FastAPI + PostGIS) pour créer, consulter, modifier, supprimer et
interroger géographiquement des parcelles cadastrales du centre-ville de
Toulouse.

## Stack

- **Python 3.12 / FastAPI** — framework léger, validation automatique via
  Pydantic, doc interactive gratuite (`/docs`).
- **PostgreSQL + PostGIS** — imposé par le sujet.
- **SQLAlchemy 2.0 + GeoAlchemy2** — ORM classique + extension géospatiale,
  pour écrire les requêtes PostGIS (`ST_Intersects`, `ST_Touches`, `ST_Area`,
  `ST_Transform`...) en Python plutôt qu'en SQL brut, tout en gardant le
  contrôle total sur les requêtes générées.
- **Shapely** — validation géométrique côté application (type, validité)
  avant d'aller en base.
## Démarrage rapide

```bash
python -m venv .venv  
.venv\Scripts\activate.bat
pip install -r requirements.txt

createdb -h localhost -p {port} -U postgres geofoncier
// enable the PostGIS extension on it
psql geofoncier -c "CREATE EXTENSION postgis;"

setx DATABASE_URL "postgresql://postgres:yourpassword@localhost:{port}/geofoncier"
uvicorn app.main:app --reload

python -m app.import_csv parcelles.csv
```

## Tests

```bash
pytest -v
```

Les tests sont des tests d'intégration qui tournent contre une vraie base
PostGIS (table `parcelles` vidée avant chaque test) : c'est le seul moyen de
tester honnêtement la logique spatiale (chevauchement, mitoyenneté...), qui
vit dans PostGIS et pas en Python pur. Ils couvrent : création/lecture,
identifiant dupliqué (409), chevauchement rejeté (409), parcelles mitoyennes
acceptées (201), calcul des voisines, filtre par bbox, mise à jour (y compris
mise à jour vers une géométrie qui chevauche), suppression, géométrie
invalide (400).

## Modèle de données

Table unique `parcelles` :

| colonne | type | notes |
|---|---|---|
| id | serial | PK technique |
| code_insee, prefixe, section, numero | varchar | identifiant métier, contrainte `UNIQUE` sur le quadruplet |
| geom | `geometry(Polygon, 4326)` | géométrie en WGS84, comme le GeoJSON en entrée/sortie ; index GiST |
| bbox_min_lon/lat, bbox_max_lon/lat | float | bounding box calculée et stockée explicitement |
| surface_m2 | float | calculée via PostGIS, jamais fournie par le client |

Un seul type de géométrie (Polygon) et une seule table ont suffi : le
périmètre du sujet ne demandait pas de gérer les multi-polygones ni
l'historique des parcelles, donc j'ai évité la sur-ingénierie.

## Endpoints

| Méthode | Route | Description |
|---|---|---|
| POST | `/parcelles` | Créer une parcelle |
| GET | `/parcelles/{id}` | Consulter une parcelle |
| PUT | `/parcelles/{id}` | Modifier une parcelle (partiel) |
| DELETE | `/parcelles/{id}` | Supprimer une parcelle |
| GET | `/parcelles?bbox=min_lon,min_lat,max_lon,max_lat` | Parcelles visibles dans une zone rectangulaire |
| POST | `/parcelles/recherche` | Parcelles intersectant une géométrie GeoJSON arbitraire |
| GET | `/parcelles/{id}/voisines` | Parcelles mitoyennes |
| GET | `/health` | Ping |

Exemple de création :

```bash
curl -X POST http://localhost:8000/parcelles \
  -H "Content-Type: application/json" \
  -d '{
    "code_insee": "31555",
    "prefixe": "000",
    "section": "ZZ",
    "numero": "9999",
    "geometry": {
      "type": "Polygon",
      "coordinates": [[[1.44,43.60],[1.45,43.60],[1.45,43.61],[1.44,43.61],[1.44,43.60]]]
    }
  }'
```
