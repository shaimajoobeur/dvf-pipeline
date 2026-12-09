"""Étape 4 — Conformité RGPD : production du jeu de données de sortie.

Les ventes DVF sont des données personnelles INDIRECTES : une adresse et
une date suffisent à retrouver le vendeur (via le cadastre ou le voisinage).
Cette étape transforme les ventes géocodées en un jeu de données utilisable
pour entraîner un modèle de prix au m², sans adresse ni date exacte.

Mesures appliquées (à reprendre dans le rapport et le registre) :
1. SUPPRESSION des identifiants : adresse, numéro, voie, parcelle cadastrale,
   coordonnées exactes (géocodage et DVF), libellé renvoyé par l'API,
   valeur foncière exacte (elle permettrait de retrouver la ligne dans
   le fichier DVF public).
2. PSEUDONYMISATION de id_mutation par HMAC-SHA256 avec une clé secrète
   stockée hors du dépôt : on peut retrouver une vente seulement si on a la clé.
3. GÉNÉRALISATION : position ramenée à une case de grille de 500 m,
   date ramenée au trimestre, prix au m² arrondi à 10 €, terrain arrondi.
4. K-ANONYMAT : chaque combinaison (case, trimestre, type de bien) doit
   contenir au moins k = 5 ventes ; les groupes plus petits sont supprimés.
5. QUALITÉ : on ne garde que les géocodages fiables et cohérents avec la
   parcelle DVF (distance <= seuil du contrôle qualité).

Usage :
    python -m src.transform.anonymize
"""
import argparse
import hashlib
import hmac
import json
import secrets
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from src.quality.validate import distance_m
from src.utils.logging_config import get_logger

RAYON_TERRE_M = 6_371_000
LAT_REF = np.radians(46.5)  # latitude de référence (centre de la France) pour la grille

COLONNES_SORTIE = [
    "id_vente", "periode", "annee", "type_local", "code_commune",
    "case_id", "case_lat", "case_lon",
    "surface_reelle_bati", "nombre_pieces_principales", "surface_terrain",
    "prix_m2",
]


def charger_cle(chemin: str, logger) -> bytes:
    """Lit la clé secrète ; la crée au premier lancement (fichier non versionné)."""
    p = Path(chemin)
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(secrets.token_hex(32), encoding="utf-8")
        logger.warning("Nouvelle clé de pseudonymisation créée dans %s "
                       "(à conserver hors du dépôt)", p)
    return p.read_text(encoding="utf-8").strip().encode()


def pseudonymiser(valeurs: pd.Series, cle: bytes) -> pd.Series:
    return valeurs.astype(str).map(
        lambda v: hmac.new(cle, v.encode(), hashlib.sha256).hexdigest()[:16])


def grille(lat: pd.Series, lon: pd.Series, taille_m: float) -> pd.DataFrame:
    """Ramène chaque point au centre de sa case de grille (projection simple)."""
    x = np.radians(lon) * RAYON_TERRE_M * np.cos(LAT_REF)
    y = np.radians(lat) * RAYON_TERRE_M
    ix, iy = np.floor(x / taille_m).astype(int), np.floor(y / taille_m).astype(int)
    cx, cy = (ix + 0.5) * taille_m, (iy + 0.5) * taille_m
    return pd.DataFrame({
        "case_id": ix.astype(str) + "_" + iy.astype(str),
        "case_lat": np.degrees(cy / RAYON_TERRE_M).round(5),
        "case_lon": np.degrees(cx / (RAYON_TERRE_M * np.cos(LAT_REF))).round(5),
    }, index=lat.index)


def anonymiser(df: pd.DataFrame, cfg: dict, distance_max_m: float,
               cle: bytes) -> tuple[pd.DataFrame, dict]:
    df = df.reset_index(drop=True)   # index unique : indispensable pour la jointure grille
    stats = {"ventes_entree": len(df)}

    # 5. Qualité : géocodage fiable et cohérent avec la parcelle DVF
    dist = distance_m(df["geo_lat"], df["geo_lon"], df["dvf_lat"], df["dvf_lon"])
    garder = df["geo_fiable"].fillna(False) & (dist <= distance_max_m)
    stats["retirees_geocodage_non_fiable_ou_incoherent"] = int((~garder).sum())
    df = df[garder].copy()

    # 2. Pseudonymisation de l'identifiant
    df["id_vente"] = pseudonymiser(df["id_mutation"], cle)

    # 3. Généralisation spatiale, temporelle et des valeurs
    df = df.join(grille(df["geo_lat"], df["geo_lon"], cfg["taille_case_m"]))
    df["periode"] = df["date_mutation"].dt.to_period(cfg["periode"]).astype(str)
    df["annee"] = df["date_mutation"].dt.year
    pas = cfg["arrondi_prix_m2"]
    for col in ["prix_m2", "surface_reelle_bati", "surface_terrain"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("Float64")
    df["prix_m2"] = (df["prix_m2"] / pas).round() * pas
    df["surface_reelle_bati"] = df["surface_reelle_bati"].round()
    df["surface_terrain"] = (df["surface_terrain"] / 10).round() * 10

    # 4. k-anonymat sur les quasi-identifiants
    quasi = ["case_id", "periode", "type_local"]
    taille_groupe = df.groupby(quasi)["id_vente"].transform("size")
    stats["retirees_k_anonymat"] = int((taille_groupe < cfg["k_anonymat"]).sum())
    df = df[taille_groupe >= cfg["k_anonymat"]]

    # 1. Suppression : on ne garde QUE les colonnes autorisées (liste blanche)
    sortie = df[COLONNES_SORTIE].reset_index(drop=True)
    stats["ventes_sortie"] = len(sortie)
    stats["taux_conservation"] = round(len(sortie) / max(stats["ventes_entree"], 1), 4)
    stats["nb_cases"] = int(sortie["case_id"].nunique())
    stats["taille_min_groupe"] = int(
        sortie.groupby(quasi)["id_vente"].size().min()) if len(sortie) else 0
    return sortie, stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Pseudonymisation / généralisation RGPD")
    parser.add_argument("--config", default="config/config.yaml")
    args = parser.parse_args()
    with open(args.config, encoding="utf-8") as f:
        config = yaml.safe_load(f)
    cfg = config["rgpd"]
    logger = get_logger("anonymize", config["logs"]["dossier"])

    df = pd.read_parquet(cfg["entree"])
    cle = charger_cle(cfg["fichier_cle"], logger)
    sortie, stats = anonymiser(df, cfg, config["qualite"]["distance_max_m"], cle)

    Path(cfg["sortie"]).parent.mkdir(parents=True, exist_ok=True)
    sortie.to_parquet(cfg["sortie"], index=False)
    Path(cfg["stats"]).parent.mkdir(parents=True, exist_ok=True)
    Path(cfg["stats"]).write_text(json.dumps(stats, indent=2, ensure_ascii=False),
                                  encoding="utf-8")
    for cle_stat, val in stats.items():
        logger.info("%-45s %s", cle_stat, val)
    logger.info("Écrit %s", cfg["sortie"])


if __name__ == "__main__":
    main()
