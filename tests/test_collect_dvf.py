"""Tests de la collecte DVF avec un faux serveur HTTP local.

Le serveur renvoie d'abord des erreurs 503, puis le fichier :
on vérifie que les reprises fonctionnent, que le fichier et ses
métadonnées sont écrits, et qu'une source invalide fait échouer l'étape.
"""
import gzip
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from src.collect.collect_dvf import COLONNES_ATTENDUES, collecter

ENTETE = ",".join(sorted(COLONNES_ATTENDUES))
LIGNE = ",".join("x" for _ in COLONNES_ATTENDUES)
CSV_OK = gzip.compress(f"{ENTETE}\n{LIGNE}\n{LIGNE}\n".encode("utf-8"))


def lancer_serveur(nb_echecs: int, contenu: bytes):
    etat = {"appels": 0}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            etat["appels"] += 1
            if etat["appels"] <= nb_echecs:
                self.send_response(503)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(contenu)))
            self.end_headers()
            self.wfile.write(contenu)

        def log_message(self, *args):
            pass

    serveur = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    return serveur, etat


def config(tmp_path, port):
    return {
        "dvf": {
            "departement": "35",
            "annees": [2024],
            "url_template": f"http://127.0.0.1:{port}/{{annee}}/{{departement}}.csv.gz",
            "dossier_sortie": str(tmp_path / "raw"),
        },
        "http": {"timeout_s": 5, "max_retries": 3, "backoff_factor": 0.01},
        "logs": {"dossier": str(tmp_path / "logs")},
    }


@pytest.fixture(autouse=True)
def sans_proxy(monkeypatch):
    for var in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        monkeypatch.delenv(var, raising=False)


def test_reprises_puis_succes(tmp_path):
    serveur, etat = lancer_serveur(nb_echecs=2, contenu=CSV_OK)
    fichiers = collecter(config(tmp_path, serveur.server_port))
    serveur.shutdown()

    assert etat["appels"] == 3                      # 2 échecs + 1 succès
    assert fichiers[0].exists()
    meta = json.loads(fichiers[0].with_suffix(".meta.json").read_text())
    assert meta["nb_lignes"] == 2
    assert len(meta["sha256"]) == 64


def test_idempotence(tmp_path):
    serveur, etat = lancer_serveur(nb_echecs=0, contenu=CSV_OK)
    cfg = config(tmp_path, serveur.server_port)
    collecter(cfg)
    collecter(cfg)                                  # 2e passage : pas de téléchargement
    serveur.shutdown()
    assert etat["appels"] == 1


def test_echec_si_toujours_en_erreur(tmp_path):
    serveur, _ = lancer_serveur(nb_echecs=99, contenu=CSV_OK)
    with pytest.raises(RuntimeError):
        collecter(config(tmp_path, serveur.server_port))
    serveur.shutdown()
    assert not list((tmp_path / "raw").glob("*.csv.gz"))   # aucun fichier partiel


def test_echec_si_colonnes_manquantes(tmp_path):
    mauvais = gzip.compress(b"a,b,c\n1,2,3\n")
    serveur, _ = lancer_serveur(nb_echecs=0, contenu=mauvais)
    with pytest.raises(RuntimeError):
        collecter(config(tmp_path, serveur.server_port))
    serveur.shutdown()
