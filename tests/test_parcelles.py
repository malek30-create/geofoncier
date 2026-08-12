"""
Tests d'intégration : nécessitent une vraie base PostGIS accessible via
DATABASE_URL (voir README - `docker-compose up -d db` puis `pytest`).
"""

SQUARE_A = {
    "type": "Polygon",
    "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]],
}

# Touche SQUARE_A sur l'arête x=1 -> mitoyenne valide, pas un chevauchement.
SQUARE_B_TOUCHING = {
    "type": "Polygon",
    "coordinates": [[[1, 0], [2, 0], [2, 1], [1, 1], [1, 0]]],
}

# Recouvre partiellement SQUARE_A -> doit être rejetée.
SQUARE_C_OVERLAPPING = {
    "type": "Polygon",
    "coordinates": [[[0.5, 0.5], [1.5, 0.5], [1.5, 1.5], [0.5, 1.5], [0.5, 0.5]]],
}

# Loin de tout -> aucun conflit.
SQUARE_D_FAR = {
    "type": "Polygon",
    "coordinates": [[[10, 10], [11, 10], [11, 11], [10, 11], [10, 10]]],
}


def make_payload(geometry, section="AA", numero="0001", code_insee="31555", prefixe="000"):
    return {
        "code_insee": code_insee,
        "prefixe": prefixe,
        "section": section,
        "numero": numero,
        "geometry": geometry,
    }


def test_create_and_get_parcelle(client):
    resp = client.post("/parcelles", json=make_payload(SQUARE_A))
    assert resp.status_code == 201
    body = resp.json()
    assert body["properties"]["code_insee"] == "31555"
    assert body["properties"]["surface_m2"] > 0
    parcelle_id = body["properties"]["id"]

    resp = client.get(f"/parcelles/{parcelle_id}")
    assert resp.status_code == 200
    assert resp.json()["properties"]["id"] == parcelle_id


def test_get_unknown_parcelle_404(client):
    resp = client.get("/parcelles/999999")
    assert resp.status_code == 404


def test_duplicate_identifiant_rejected(client):
    client.post("/parcelles", json=make_payload(SQUARE_A, numero="0001"))
    resp = client.post("/parcelles", json=make_payload(SQUARE_D_FAR, numero="0001"))
    assert resp.status_code == 409


def test_touching_parcelle_is_accepted(client):
    resp_a = client.post("/parcelles", json=make_payload(SQUARE_A, numero="0001"))
    assert resp_a.status_code == 201

    resp_b = client.post("/parcelles", json=make_payload(SQUARE_B_TOUCHING, numero="0002"))
    assert resp_b.status_code == 201


def test_overlapping_parcelle_is_rejected(client):
    resp_a = client.post("/parcelles", json=make_payload(SQUARE_A, numero="0001"))
    assert resp_a.status_code == 201

    resp_c = client.post("/parcelles", json=make_payload(SQUARE_C_OVERLAPPING, numero="0003"))
    assert resp_c.status_code == 409
    assert resp_a.json()["properties"]["id"] in resp_c.json()["detail"]["conflicting_ids"]


def test_voisines(client):
    id_a = client.post("/parcelles", json=make_payload(SQUARE_A, numero="0001")).json()["properties"]["id"]
    id_b = client.post("/parcelles", json=make_payload(SQUARE_B_TOUCHING, numero="0002")).json()["properties"]["id"]
    client.post("/parcelles", json=make_payload(SQUARE_D_FAR, numero="0004"))  # ne touche personne

    resp = client.get(f"/parcelles/{id_a}/voisines")
    assert resp.status_code == 200
    ids = [f["properties"]["id"] for f in resp.json()["features"]]
    assert ids == [id_b]


def test_list_in_bbox(client):
    client.post("/parcelles", json=make_payload(SQUARE_A, numero="0001"))
    client.post("/parcelles", json=make_payload(SQUARE_D_FAR, numero="0004"))

    resp = client.get("/parcelles", params={"bbox": "-1,-1,2,2"})
    assert resp.status_code == 200
    features = resp.json()["features"]
    assert len(features) == 1
    assert features[0]["properties"]["numero"] == "0001"


def test_update_parcelle(client):
    parcelle_id = client.post("/parcelles", json=make_payload(SQUARE_A, numero="0001")).json()["properties"]["id"]

    resp = client.put(f"/parcelles/{parcelle_id}", json={"numero": "0099"})
    assert resp.status_code == 200
    assert resp.json()["properties"]["numero"] == "0099"


def test_update_to_overlapping_geometry_rejected(client):
    client.post("/parcelles", json=make_payload(SQUARE_A, numero="0001"))
    id_d = client.post("/parcelles", json=make_payload(SQUARE_D_FAR, numero="0004")).json()["properties"]["id"]

    resp = client.put(f"/parcelles/{id_d}", json={"geometry": SQUARE_C_OVERLAPPING})
    assert resp.status_code == 409


def test_delete_parcelle(client):
    parcelle_id = client.post("/parcelles", json=make_payload(SQUARE_A, numero="0001")).json()["properties"]["id"]

    resp = client.delete(f"/parcelles/{parcelle_id}")
    assert resp.status_code == 204

    resp = client.get(f"/parcelles/{parcelle_id}")
    assert resp.status_code == 404


def test_invalid_geometry_rejected(client):
    bowtie = {
        "type": "Polygon",
        "coordinates": [[[0, 0], [1, 1], [1, 0], [0, 1], [0, 0]]],  # auto-intersection
    }
    resp = client.post("/parcelles", json=make_payload(bowtie))
    assert resp.status_code == 400
