"""Étape 3 — Contrôles qualité automatisés avec great_expectations (GX 1.x).

Les règles de qualité sont écrites EN CODE (fonction suite_ventes_geocodees) :
elles sont donc versionnées dans Git avec le reste du pipeline.

Sorties :
- reports/qualite/<suite>.json : résultat détaillé, lisible par une machine ;
- reports/qualite/<suite>.md   : rapport de qualité lisible (pour le rendu) ;
- gx/uncommitted/data_docs/local_site/index.html : rapport HTML de GX
  (Data Docs), à ouvrir dans un navigateur et à capturer pour les slides.

Si un contrôle échoue, le script sort avec le code 1 : Airflow marque
la tâche en échec et la suite du pipeline ne s'exécute pas.

Usage :
    python -m src.quality.validate                       # avant RGPD
    python -m src.quality.validate --suite sortie_rgpd   # sortie finale
"""
import argparse
import json
import sys
from pathlib import Path

import great_expectations as gx
import great_expectations.expectations as gxe
import numpy as np
import pandas as pd
import yaml

from src.utils.logging_config import get_logger


def distance_m(lat1, lon1, lat2, lon2) -> pd.Series:
    """Distance à vol d'oiseau en mètres (formule de haversine)."""
    r = 6_371_000
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dphi, dlmb = p2 - p1, np.radians(lon2 - lon1)
    a = np.sin(dphi / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dlmb / 2) ** 2
    return 2 * r * np.arcsin(np.sqrt(a))


def preparer(df: pd.DataFrame) -> pd.DataFrame:
    """Ajoute les colonnes calculées nécessaires aux contrôles."""
    df = df.copy()
    df["distance_geo_dvf_m"] = distance_m(df["geo_lat"], df["geo_lon"],
                                          df["dvf_lat"], df["dvf_lon"]).round(1)
    return df


def suite_ventes_geocodees(cfg: dict) -> list:
    """Contrôles sur les ventes nettoyées et géocodées (avant RGPD)."""
    return [
        # --- Volume et structure
        gxe.ExpectTableRowCountToBeBetween(min_value=cfg["nb_ventes_min"]),
        gxe.ExpectTableColumnsToMatchSet(
            column_set=["id_mutation", "date_mutation", "type_local", "valeur_fonciere",
                        "surface_reelle_bati", "prix_m2", "code_commune", "geo_lat",
                        "geo_lon", "geo_score", "geo_type", "geo_fiable"],
            exact_match=False),
        # --- Unicité : une ligne = une vente
        gxe.ExpectColumnValuesToNotBeNull(column="id_mutation"),
        gxe.ExpectColumnValuesToBeUnique(column="id_mutation"),
        # --- Règles métier du nettoyage
        gxe.ExpectColumnValuesToBeInSet(column="type_local", value_set=["Maison", "Appartement"]),
        gxe.ExpectColumnValuesToNotBeNull(column="prix_m2"),
        gxe.ExpectColumnValuesToBeBetween(column="prix_m2", min_value=500, max_value=25000),
        gxe.ExpectColumnValuesToBeBetween(column="surface_reelle_bati", min_value=9),
        gxe.ExpectColumnValuesToBeBetween(column="valeur_fonciere", min_value=1, strict_min=False),
        gxe.ExpectColumnMedianToBeBetween(column="prix_m2", min_value=cfg["prix_m2_median_min"],
                                          max_value=cfg["prix_m2_median_max"]),
        gxe.ExpectColumnValuesToNotBeNull(column="date_mutation"),
        gxe.ExpectColumnValuesToMatchRegex(column="code_commune", regex=r"^(\d{5}|2[AB]\d{3})$"),
        # --- Géocodage
        gxe.ExpectColumnValuesToBeBetween(column="geo_score", min_value=0, max_value=1),
        gxe.ExpectColumnValuesToBeInSet(column="geo_fiable", value_set=[True],
                                        mostly=cfg["taux_geocodage_fiable_min"]),
        gxe.ExpectColumnValuesToBeBetween(column="geo_lat", min_value=41, max_value=51.5),
        gxe.ExpectColumnValuesToBeBetween(column="geo_lon", min_value=-5.5, max_value=10),
        # Contrôle INDÉPENDANT : notre géocodage est proche de la parcelle DVF
        gxe.ExpectColumnValuesToBeBetween(column="distance_geo_dvf_m", min_value=0,
                                          max_value=cfg["distance_max_m"],
                                          mostly=cfg["part_sous_distance_min"]),
    ]


COLONNES_AUTORISEES_SORTIE = [
    "id_vente", "periode", "annee", "type_local", "code_commune",
    "case_id", "case_lat", "case_lon",
    "surface_reelle_bati", "nombre_pieces_principales", "surface_terrain", "prix_m2",
]


def preparer_sortie(df: pd.DataFrame) -> pd.DataFrame:
    """Ajoute la taille du groupe (case, période, type) pour contrôler le k-anonymat."""
    df = df.copy()
    df["taille_groupe_k"] = df.groupby(["case_id", "periode", "type_local"])[
        "id_vente"].transform("size")
    return df


def suite_sortie_rgpd(cfg: dict, k: int) -> list:
    """Contrôles sur le jeu de données final (après RGPD) : le garde-fou de conformité."""
    return [
        gxe.ExpectTableRowCountToBeBetween(min_value=cfg["nb_ventes_min"]),
        # RGPD : EXACTEMENT les colonnes autorisées -> aucune adresse, parcelle,
        # coordonnée exacte, date exacte ou valeur foncière ne peut sortir
        gxe.ExpectTableColumnsToMatchSet(
            column_set=COLONNES_AUTORISEES_SORTIE + ["taille_groupe_k"], exact_match=True),
        # RGPD : k-anonymat respecté
        gxe.ExpectColumnValuesToBeBetween(column="taille_groupe_k", min_value=k),
        # RGPD : période au trimestre, pas de date exacte
        gxe.ExpectColumnValuesToMatchRegex(column="periode", regex=r"^\d{4}Q[1-4]$"),
        # RGPD : identifiant pseudonymisé (16 caractères hexadécimaux), unique
        gxe.ExpectColumnValuesToMatchRegex(column="id_vente", regex=r"^[0-9a-f]{16}$"),
        gxe.ExpectColumnValuesToBeUnique(column="id_vente"),
        # Qualité de la cible du futur modèle
        gxe.ExpectColumnValuesToNotBeNull(column="prix_m2"),
        gxe.ExpectColumnValuesToBeBetween(column="prix_m2", min_value=500, max_value=25000),
        gxe.ExpectColumnMedianToBeBetween(column="prix_m2", min_value=cfg["prix_m2_median_min"],
                                          max_value=cfg["prix_m2_median_max"]),
        gxe.ExpectColumnValuesToBeInSet(column="type_local", value_set=["Maison", "Appartement"]),
        gxe.ExpectColumnValuesToNotBeNull(column="case_id"),
    ]


def valider(df: pd.DataFrame, nom: str, expectations: list, projet: str = ".") -> dict:
    """Exécute une suite GX sur un DataFrame et génère les Data Docs."""
    context = gx.get_context(mode="file", project_root_dir=projet)
    suite = gx.ExpectationSuite(name=nom)
    for exp in expectations:
        suite.add_expectation(exp)
    source = context.data_sources.add_or_update_pandas(name="pipeline_dvf")
    try:
        asset = source.get_asset(suite.name)
    except LookupError:
        asset = source.add_dataframe_asset(name=suite.name)
    try:
        batch_def = asset.get_batch_definition("complet")
    except KeyError:
        batch_def = asset.add_batch_definition_whole_dataframe("complet")

    suite = context.suites.add_or_update(suite)
    validation = context.validation_definitions.add_or_update(
        gx.ValidationDefinition(name=f"validation_{suite.name}", data=batch_def, suite=suite))
    checkpoint = context.checkpoints.add_or_update(gx.Checkpoint(
        name=f"checkpoint_{suite.name}",
        validation_definitions=[validation],
        actions=[gx.checkpoint.UpdateDataDocsAction(name="data_docs")],
        result_format={"result_format": "SUMMARY"},
    ))
    resultat = checkpoint.run(batch_parameters={"dataframe": df})
    return list(resultat.run_results.values())[0].to_json_dict()


def ecrire_rapport(res: dict, dossier: Path, nom: str, extra: dict) -> Path:
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / f"{nom}.json").write_text(json.dumps(res, indent=2, ensure_ascii=False,
                                                    default=str), encoding="utf-8")
    s = res["statistics"]
    lignes = [
        f"# Rapport qualité — suite `{nom}`", "",
        f"- **Statut global : {'✅ SUCCÈS' if res['success'] else '❌ ÉCHEC'}**",
        f"- Contrôles réussis : {s['successful_expectations']} / {s['evaluated_expectations']}"
        f" ({s['success_percent']:.1f} %)",
    ]
    lignes += [f"- {k} : {v}" for k, v in extra.items()]
    lignes += ["", "| Contrôle | Colonne | Résultat | Valeurs hors règle |",
               "|---|---|---|---|"]
    for r in res["results"]:
        cfg = r["expectation_config"]
        kw = cfg.get("kwargs", {})
        detail = r.get("result", {})
        hors = detail.get("unexpected_count")
        pct = detail.get("unexpected_percent")
        hors_txt = "" if hors is None else f"{hors} ({pct:.2f} %)" if pct is not None else str(hors)
        if "observed_value" in detail and hors is None:
            obs = detail["observed_value"]
            hors_txt = f"observé : {len(obs)} colonnes" if isinstance(obs, list) else f"observé : {obs}"
        lignes.append(f"| {cfg['type']} | {kw.get('column', '—')} | "
                      f"{'✅' if r['success'] else '❌'} | {hors_txt} |")
    chemin = dossier / f"{nom}.md"
    chemin.write_text("\n".join(lignes) + "\n", encoding="utf-8")
    return chemin


def main() -> None:
    parser = argparse.ArgumentParser(description="Contrôles qualité GX")
    parser.add_argument("--config", default="config/config.yaml")
    parser.add_argument("--suite", default="ventes_geocodees",
                        choices=["ventes_geocodees", "sortie_rgpd"])
    args = parser.parse_args()
    with open(args.config, encoding="utf-8") as f:
        config = yaml.safe_load(f)
    cfg = config["qualite"]
    logger = get_logger("validate", config["logs"]["dossier"])

    if args.suite == "ventes_geocodees":
        df = preparer(pd.read_parquet(cfg["entree"]))
        expectations = suite_ventes_geocodees(cfg)
        extra = {
            "Ventes contrôlées": len(df),
            "Distance médiane géocodage ↔ parcelle DVF":
                f"{df['distance_geo_dvf_m'].median():.0f} m",
            f"Part à moins de {cfg['distance_max_m']} m":
                f"{(df['distance_geo_dvf_m'] <= cfg['distance_max_m']).mean():.1%}",
        }
    else:
        k = config["rgpd"]["k_anonymat"]
        df = preparer_sortie(pd.read_parquet(config["rgpd"]["sortie"]))
        expectations = suite_sortie_rgpd(cfg, k)
        extra = {
            "Ventes en sortie": len(df),
            "Colonnes en sortie": ", ".join(c for c in df.columns if c != "taille_groupe_k"),
            "Taille minimale d'un groupe (k-anonymat)": int(df["taille_groupe_k"].min()),
        }

    res = valider(df, args.suite, expectations)
    rapport = ecrire_rapport(res, Path(cfg["dossier_rapports"]), args.suite, extra)

    for r in res["results"]:
        if not r["success"]:
            logger.error("ÉCHEC %s sur %s : %s", r["expectation_config"]["type"],
                         r["expectation_config"]["kwargs"].get("column"),
                         {k_: v for k_, v in r.get("result", {}).items()
                          if k_ in ("observed_value", "unexpected_count", "unexpected_percent")})
    s = res["statistics"]
    logger.info("[%s] %d / %d contrôles réussis — rapport : %s", args.suite,
                s["successful_expectations"], s["evaluated_expectations"], rapport)
    logger.info("Rapport HTML : gx/uncommitted/data_docs/local_site/index.html")
    if not res["success"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
