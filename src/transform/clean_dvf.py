"""Étape 2a — Nettoyage des fichiers DVF.

Problème principal : DVF a UNE LIGNE PAR LOCAL / PARCELLE, pas une ligne
par vente. Une vente (id_mutation) peut donc occuper plusieurs lignes :
une maison + un garage (Dépendance) + deux parcelles de terrain, etc.
La valeur foncière est le prix TOTAL de la vente, répété sur chaque ligne.

Règle retenue (à justifier dans le rapport) :
- on garde les ventes (nature_mutation = "Vente") ;
- on garde les ventes qui contiennent EXACTEMENT UN logement
  (Maison ou Appartement) ; les dépendances (garage, cave) sont tolérées ;
- on exclut les ventes contenant un local commercial / industriel,
  car le prix ne peut pas être attribué au logement seul ;
- prix au m² = valeur foncière / surface réelle bâtie du logement.

Les valeurs aberrantes sont retirées en deux temps : bornes absolues
larges (config), puis méthode IQR calculée PAR COMMUNE (un prix normal
à Guingamp est aberrant à Paris, et inversement).

Chaque filtre est compté et écrit dans reports/stats_nettoyage.json :
c'est la base du rapport qualité.

Usage :
    python -m src.transform.clean_dvf
"""
import argparse
import json
from pathlib import Path

import pandas as pd
import yaml

from src.utils.logging_config import get_logger

COLONNES_LUES = [
    "id_mutation", "date_mutation", "nature_mutation", "valeur_fonciere",
    "adresse_numero", "adresse_suffixe", "adresse_nom_voie", "code_postal",
    "code_commune", "nom_commune", "id_parcelle", "type_local",
    "surface_reelle_bati", "nombre_pieces_principales",
    "code_nature_culture", "surface_terrain", "longitude", "latitude",
]
# Codes : lus en texte pour garder les zéros initiaux ("01400", "2A004"...)
TYPES_TEXTE = {c: "string" for c in [
    "id_mutation", "adresse_numero", "adresse_suffixe", "adresse_nom_voie",
    "code_postal", "code_commune", "nom_commune", "id_parcelle", "type_local",
    "nature_mutation", "code_nature_culture",
]}


def lire_dvf(dossier: str) -> pd.DataFrame:
    # .csv.gz (téléchargé par la collecte) ou .csv (fichier déposé à la main)
    fichiers = sorted(list(Path(dossier).glob("*.csv.gz")) + list(Path(dossier).glob("*.csv")))
    if not fichiers:
        raise FileNotFoundError(f"Aucun fichier DVF dans {dossier} : lancer la collecte")
    return pd.concat(
        (pd.read_csv(f, usecols=COLONNES_LUES, dtype=TYPES_TEXTE, low_memory=False)
         for f in fichiers),
        ignore_index=True,
    )


def en_nombre(serie: pd.Series) -> pd.Series:
    """Convertit en nombre en acceptant la virgule décimale du fichier brut."""
    return pd.to_numeric(serie.astype("string").str.replace(",", ".", regex=False),
                         errors="coerce")


def nettoyer(brut: pd.DataFrame, cfg: dict) -> tuple[pd.DataFrame, dict]:
    stats = {"lignes_brutes": len(brut), "ventes_brutes": brut["id_mutation"].nunique()}

    df = brut.copy()
    df["valeur_fonciere"] = en_nombre(df["valeur_fonciere"])
    df["surface_reelle_bati"] = en_nombre(df["surface_reelle_bati"])
    df["surface_terrain"] = en_nombre(df["surface_terrain"])
    df["nombre_pieces_principales"] = en_nombre(df["nombre_pieces_principales"])
    # Coordonnées DVF (centroïde de la parcelle) : gardées uniquement pour
    # CONTRÔLER le géocodage (distance), supprimées à l'étape RGPD.
    df["dvf_lon"] = en_nombre(df["longitude"])
    df["dvf_lat"] = en_nombre(df["latitude"])
    df["date_mutation"] = pd.to_datetime(df["date_mutation"], errors="coerce")

    # 1. Ventes uniquement (on écarte échanges, adjudications, VEFA...)
    df = df[df["nature_mutation"] == "Vente"]
    stats["ventes_apres_filtre_nature"] = df["id_mutation"].nunique()

    # 2. Composition de chaque vente
    types = cfg["types_locaux"]
    compo = df.groupby("id_mutation").agg(
        nb_logements=("type_local", lambda s: s.isin(types).sum()),
        nb_autres_locaux=("type_local",
                          lambda s: (s.notna() & ~s.isin(types + ["Dépendance"])).sum()),
    )
    ids_ok = compo.index[(compo["nb_logements"] == 1) & (compo["nb_autres_locaux"] == 0)]
    stats["ventes_un_seul_logement"] = len(ids_ok)
    df = df[df["id_mutation"].isin(ids_ok)]

    # 3. Surface de terrain totale de la vente (une seule fois par parcelle/culture)
    terrain = (df.drop_duplicates(["id_mutation", "id_parcelle", "code_nature_culture"])
                 .groupby("id_mutation")["surface_terrain"].sum(min_count=1))

    # 4. Une ligne par vente : celle du logement
    ventes = (df[df["type_local"].isin(types)]
              .drop_duplicates("id_mutation")
              .set_index("id_mutation"))
    ventes["surface_terrain"] = terrain
    ventes = ventes.reset_index()

    # 5. Valeurs manquantes ou aberrantes
    avant = len(ventes)
    ventes = ventes.dropna(subset=["valeur_fonciere", "surface_reelle_bati", "date_mutation"])
    ventes = ventes[(ventes["valeur_fonciere"] > 0)
                    & (ventes["surface_reelle_bati"] >= cfg["surface_min_m2"])]
    stats["ventes_retirees_valeurs_manquantes_ou_nulles"] = avant - len(ventes)

    ventes["prix_m2"] = (ventes["valeur_fonciere"] / ventes["surface_reelle_bati"]).round(2)
    avant = len(ventes)
    ventes = ventes[ventes["prix_m2"].between(cfg["prix_m2_min"], cfg["prix_m2_max"])]
    stats["ventes_retirees_prix_m2_hors_bornes"] = avant - len(ventes)

    # 6. Valeurs aberrantes relatives à chaque commune (méthode IQR / Tukey) :
    #    on retire ce qui sort de [Q1 - k*IQR ; Q3 + k*IQR] dans la commune.
    #    Seulement pour les communes avec assez de ventes pour que les quartiles aient un sens.
    if cfg.get("filtre_iqr", True):
        k, n_min = cfg.get("iqr_k", 1.5), cfg.get("iqr_min_ventes", 30)
        grp = ventes.groupby("code_commune")["prix_m2"]
        q1, q3, n = grp.transform("quantile", 0.25), grp.transform("quantile", 0.75), grp.transform("size")
        iqr = q3 - q1
        hors = (n >= n_min) & ((ventes["prix_m2"] < q1 - k * iqr) | (ventes["prix_m2"] > q3 + k * iqr))
        stats["ventes_retirees_aberrantes_iqr_commune"] = int(hors.sum())
        ventes = ventes[~hors]

    colonnes = [
        "id_mutation", "date_mutation", "type_local", "valeur_fonciere",
        "surface_reelle_bati", "nombre_pieces_principales", "surface_terrain", "prix_m2",
        # colonnes d'adresse : nécessaires au géocodage, SUPPRIMÉES à l'étape RGPD
        "adresse_numero", "adresse_suffixe", "adresse_nom_voie",
        "code_postal", "code_commune", "nom_commune", "id_parcelle",
        "dvf_lon", "dvf_lat",
    ]
    ventes = ventes[colonnes].reset_index(drop=True)
    stats["ventes_finales"] = len(ventes)
    stats["taux_conservation"] = round(len(ventes) / max(stats["ventes_brutes"], 1), 4)
    return ventes, stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Nettoyage DVF")
    parser.add_argument("--config", default="config/config.yaml")
    args = parser.parse_args()
    with open(args.config, encoding="utf-8") as f:
        config = yaml.safe_load(f)
    cfg = config["nettoyage"]
    logger = get_logger("clean_dvf", config["logs"]["dossier"])

    brut = lire_dvf(cfg["entree"])
    logger.info("Lu %d lignes DVF", len(brut))
    ventes, stats = nettoyer(brut, cfg)

    Path(cfg["sortie"]).parent.mkdir(parents=True, exist_ok=True)
    ventes.to_parquet(cfg["sortie"], index=False)
    Path(cfg["stats"]).parent.mkdir(parents=True, exist_ok=True)
    Path(cfg["stats"]).write_text(json.dumps(stats, indent=2, ensure_ascii=False),
                                  encoding="utf-8")
    for cle, val in stats.items():
        logger.info("%-45s %s", cle, val)
    logger.info("Écrit %s", cfg["sortie"])


if __name__ == "__main__":
    main()
