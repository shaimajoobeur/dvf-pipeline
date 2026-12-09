"""Étape 2b — Géocodage avec l'API Adresse (source « API »).

Pour chaque vente, on envoie l'adresse à l'API de géocodage de la
Géoplateforme (IGN), qui a repris l'API Adresse de la BAN :
    GET https://data.geopf.fr/geocodage/search?q=...&citycode=...&limit=1

Points clés :
- CACHE sur disque (JSONL) : chaque réponse est ajoutée au fur et à mesure.
  Si le script est interrompu, on relance et il reprend là où il s'était
  arrêté, sans rappeler l'API pour les adresses déjà traitées ;
- DÉDOUBLONNAGE : une adresse n'est demandée qu'une fois ;
- LIMITE DE DÉBIT : on ne dépasse pas N requêtes par seconde ;
- REPRISES : session HTTP avec retries (429, 5xx) ;
- ERREURS : une adresse en erreur n'est pas mise en cache (elle sera
  retentée au prochain lancement) ; au-delà d'un taux d'échec, l'étape
  échoue pour qu'Airflow le signale.

Usage :
    python -m src.collect.geocode
"""
import argparse
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd
import requests
import yaml

from src.utils.http import creer_session
from src.utils.logging_config import get_logger


def construire_requete(ligne: pd.Series) -> str:
    morceaux = [ligne.get("adresse_numero"), ligne.get("adresse_suffixe"),
                ligne.get("adresse_nom_voie"), ligne.get("code_postal"),
                ligne.get("nom_commune")]
    return " ".join(str(m) for m in morceaux if pd.notna(m) and str(m).strip())


class LimiteurDebit:
    """Autorise au plus `par_seconde` appels par seconde, entre plusieurs threads."""

    def __init__(self, par_seconde: float):
        self.intervalle = 1.0 / par_seconde
        self.prochain = time.monotonic()
        self.verrou = threading.Lock()

    def attendre(self) -> None:
        with self.verrou:
            maintenant = time.monotonic()
            attente = self.prochain - maintenant
            self.prochain = max(maintenant, self.prochain) + self.intervalle
        if attente > 0:
            time.sleep(attente)


def charger_cache(chemin: Path) -> dict:
    cache = {}
    if chemin.exists():
        with open(chemin, encoding="utf-8") as f:
            for ligne in f:
                if ligne.strip():
                    entree = json.loads(ligne)
                    cache[entree["cle"]] = entree
    return cache


def geocoder_une(session, url, q, citycode, limiteur, timeout=30) -> dict:
    limiteur.attendre()
    params = {"q": q, "limit": 1, "index": "address", "autocomplete": 0}
    if citycode:
        params["citycode"] = citycode
    r = session.get(url, params=params, timeout=timeout)
    r.raise_for_status()
    features = r.json().get("features", [])
    if not features:
        return {"geo_lon": None, "geo_lat": None, "geo_score": 0.0,
                "geo_type": None, "geo_citycode": None, "geo_label": None}
    f = features[0]
    lon, lat = f["geometry"]["coordinates"]
    p = f["properties"]
    return {"geo_lon": lon, "geo_lat": lat, "geo_score": p.get("score"),
            "geo_type": p.get("type"), "geo_citycode": p.get("citycode"),
            "geo_label": p.get("label")}


def geocoder(df: pd.DataFrame, cfg: dict, http_cfg: dict, logger) -> pd.DataFrame:
    df = df.copy()
    df["geo_requete"] = df.apply(construire_requete, axis=1)
    df["geo_cle"] = df["geo_requete"] + "|" + df["code_commune"].fillna("")

    chemin_cache = Path(cfg["cache"])
    chemin_cache.parent.mkdir(parents=True, exist_ok=True)
    cache = charger_cache(chemin_cache)

    a_faire = (df.drop_duplicates("geo_cle")
                 .loc[lambda d: ~d["geo_cle"].isin(cache.keys()),
                      ["geo_cle", "geo_requete", "code_commune"]])
    logger.info("%d adresses uniques, %d déjà en cache, %d à géocoder",
                df["geo_cle"].nunique(), len(cache), len(a_faire))

    session = creer_session(http_cfg["max_retries"], http_cfg["backoff_factor"])
    limiteur = LimiteurDebit(cfg["requetes_par_seconde"])
    verrou_fichier = threading.Lock()
    echecs = 0

    with open(chemin_cache, "a", encoding="utf-8") as f_cache, \
            ThreadPoolExecutor(max_workers=cfg["nb_threads"]) as pool:
        futures = {
            pool.submit(geocoder_une, session, cfg["url"], r.geo_requete,
                        r.code_commune if pd.notna(r.code_commune) else None,
                        limiteur, http_cfg["timeout_s"]): r.geo_cle
            for r in a_faire.itertuples()
        }
        for i, fut in enumerate(as_completed(futures), 1):
            cle = futures[fut]
            try:
                resultat = {"cle": cle, **fut.result()}
            except (requests.RequestException, ValueError, KeyError) as e:
                echecs += 1
                logger.warning("Échec géocodage [%s] : %s", cle, e)
                continue
            cache[cle] = resultat
            with verrou_fichier:
                f_cache.write(json.dumps(resultat, ensure_ascii=False) + "\n")
                f_cache.flush()
            if i % 1000 == 0:
                logger.info("%d / %d adresses traitées", i, len(futures))

    taux_echec = echecs / max(len(a_faire), 1)
    logger.info("Échecs réseau : %d (%.1f %%)", echecs, 100 * taux_echec)
    if taux_echec > cfg["taux_echec_max"]:
        raise RuntimeError(f"Taux d'échec du géocodage trop élevé : {taux_echec:.1%}"
                           " (relancer : le cache évite de tout refaire)")

    resultats = pd.DataFrame(cache.values()).rename(columns={"cle": "geo_cle"})
    sortie = df.merge(resultats, on="geo_cle", how="left").drop(columns=["geo_cle"])

    # Fiabilité : score suffisant ET commune trouvée = commune DVF
    # Fiabilité : score suffisant ET précision au moins à la rue.
    # Pas de test sur la commune : l'API est déjà filtrée par citycode,
    # ce test serait donc toujours vrai.
    sortie["geo_fiable"] = ((sortie["geo_score"] >= cfg["score_min"])
                            & sortie["geo_type"].isin(["housenumber", "street"]))
    logger.info("Géocodage fiable pour %.2f %% des ventes",
                100 * sortie["geo_fiable"].mean())
    return sortie


def main() -> None:
    parser = argparse.ArgumentParser(description="Géocodage des ventes DVF")
    parser.add_argument("--config", default="config/config.yaml")
    args = parser.parse_args()
    with open(args.config, encoding="utf-8") as f:
        config = yaml.safe_load(f)
    cfg = config["geocodage"]
    logger = get_logger("geocode", config["logs"]["dossier"])

    df = pd.read_parquet(cfg["entree"])
    sortie = geocoder(df, cfg, config["http"], logger)
    Path(cfg["sortie"]).parent.mkdir(parents=True, exist_ok=True)
    sortie.to_parquet(cfg["sortie"], index=False)
    logger.info("Écrit %s (%d lignes)", cfg["sortie"], len(sortie))


if __name__ == "__main__":
    main()
