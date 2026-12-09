"""Tests du nettoyage DVF et du géocodage (fausse API locale)."""
import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import pandas as pd
import pytest

from src.collect.geocode import geocoder
from src.transform.clean_dvf import nettoyer

CFG_NETTOYAGE = {"types_locaux": ["Maison", "Appartement"], "surface_min_m2": 9,
                 "prix_m2_min": 500, "prix_m2_max": 25000}


def ligne(idm, type_local, surface, valeur="200000", nature="Vente",
          parcelle="P1", culture=None, terrain=None):
    return {"id_mutation": idm, "date_mutation": "2024-03-15", "nature_mutation": nature,
            "valeur_fonciere": valeur, "adresse_numero": "12", "adresse_suffixe": None,
            "adresse_nom_voie": "RUE DE LA PAIX", "code_postal": "35000",
            "code_commune": "35238", "nom_commune": "Rennes", "id_parcelle": parcelle,
            "type_local": type_local, "surface_reelle_bati": surface,
            "nombre_pieces_principales": "3", "code_nature_culture": culture,
            "surface_terrain": terrain, "longitude": "-1.68", "latitude": "48.11"}


def test_nettoyage_regles_metier():
    brut = pd.DataFrame([
        # A : maison + garage + terrain sur 2 lignes -> gardée, 1 ligne
        ligne("A", "Maison", "100", culture="S", terrain="500"),
        ligne("A", "Dépendance", None, culture="S", terrain="500"),
        ligne("A", None, None, parcelle="P2", culture="J", terrain="200"),
        # B : deux appartements dans la même vente -> exclue
        ligne("B", "Appartement", "40"), ligne("B", "Appartement", "50"),
        # C : appartement + local commercial -> exclue
        ligne("C", "Appartement", "40"),
        ligne("C", "Local industriel. commercial ou assimilé", "80"),
        # D : échange, pas une vente -> exclue
        ligne("D", "Maison", "90", nature="Echange"),
        # E : prix au m² aberrant (1 € symbolique) -> exclue
        ligne("E", "Appartement", "50", valeur="1"),
        # F : valeur avec virgule décimale -> gardée
        ligne("F", "Appartement", "50", valeur="150000,50"),
    ])
    ventes, stats = nettoyer(brut, CFG_NETTOYAGE)

    assert sorted(ventes["id_mutation"]) == ["A", "F"]
    a = ventes.set_index("id_mutation").loc["A"]
    assert a["prix_m2"] == 2000.0
    assert a["surface_terrain"] == 700          # 500 + 200, sans double comptage
    assert ventes.set_index("id_mutation").loc["F", "valeur_fonciere"] == 150000.5
    assert stats["ventes_brutes"] == 6
    assert stats["ventes_finales"] == 2


# ---------- Géocodage ----------

def fausse_api(nb_echecs_503=0):
    etat = {"appels": 0}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            etat["appels"] += 1
            if etat["appels"] <= nb_echecs_503:
                self.send_response(503)
                self.end_headers()
                return
            q = parse_qs(urlparse(self.path).query)
            texte = q["q"][0]
            if "INCONNUE" in texte:
                corps = {"features": []}
            else:
                corps = {"features": [{
                    "geometry": {"coordinates": [-1.68, 48.11]},
                    "properties": {"score": 0.92, "type": "housenumber",
                                   "citycode": q.get("citycode", [""])[0],
                                   "label": texte}}]}
            data = json.dumps(corps).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, etat


@pytest.fixture(autouse=True)
def sans_proxy(monkeypatch):
    for v in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        monkeypatch.delenv(v, raising=False)


def cfg_geo(tmp_path, port):
    return {"cache": str(tmp_path / "cache.jsonl"), "url": f"http://127.0.0.1:{port}/search",
            "requetes_par_seconde": 100, "nb_threads": 4, "score_min": 0.5,
            "taux_echec_max": 0.05}


HTTP = {"timeout_s": 5, "max_retries": 3, "backoff_factor": 0.01}


def ventes_test():
    return pd.DataFrame([
        {"adresse_numero": "12", "adresse_suffixe": None, "adresse_nom_voie": "RUE A",
         "code_postal": "35000", "nom_commune": "Rennes", "code_commune": "35238"},
        {"adresse_numero": "12", "adresse_suffixe": None, "adresse_nom_voie": "RUE A",
         "code_postal": "35000", "nom_commune": "Rennes", "code_commune": "35238"},  # doublon
        {"adresse_numero": "3", "adresse_suffixe": None, "adresse_nom_voie": "RUE INCONNUE",
         "code_postal": "35000", "nom_commune": "Rennes", "code_commune": "35238"},
    ])


def test_geocodage_cache_et_dedoublonnage(tmp_path):
    srv, etat = fausse_api(nb_echecs_503=1)   # 1 panne : la reprise doit la gérer
    cfg = cfg_geo(tmp_path, srv.server_port)
    log = logging.getLogger("test")

    sortie = geocoder(ventes_test(), cfg, HTTP, log)
    assert etat["appels"] == 3                # 2 adresses uniques + 1 reprise
    assert sortie["geo_fiable"].tolist() == [True, True, False]

    # 2e lancement : tout vient du cache, aucun appel réseau
    geocoder(ventes_test(), cfg, HTTP, log)
    srv.shutdown()
    assert etat["appels"] == 3
