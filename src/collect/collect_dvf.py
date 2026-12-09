"""Étape 1 — Collecte du fichier DVF (source « fichier »).

Télécharge un CSV.gz par année pour le département choisi dans
config/config.yaml, et écrit pour chaque fichier un petit fichier de
métadonnées (URL, date, taille, empreinte SHA-256, nombre de lignes).

Garanties :
- reprises automatiques en cas d'erreur réseau (voir src/utils/http.py) ;
- écriture atomique : on télécharge dans un fichier .part, puis on le
  renomme seulement si tout s'est bien passé (jamais de fichier à moitié écrit) ;
- idempotence : si le fichier existe déjà, on ne le retélécharge pas
  (sauf avec --force) ;
- contrôle minimal : le fichier doit être un gzip lisible et contenir
  les colonnes attendues, sinon on lève une erreur.

Usage :
    python -m src.collect.collect_dvf
    python -m src.collect.collect_dvf --force
"""
import argparse
import gzip
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests
import yaml

from src.utils.http import creer_session
from src.utils.logging_config import get_logger

COLONNES_ATTENDUES = {
    "id_mutation", "date_mutation", "nature_mutation", "valeur_fonciere",
    "adresse_numero", "adresse_nom_voie", "code_postal", "code_commune",
    "nom_commune", "type_local", "surface_reelle_bati", "nombre_pieces_principales",
}


def charger_config(chemin: str = "config/config.yaml") -> dict:
    with open(chemin, encoding="utf-8") as f:
        return yaml.safe_load(f)


def sha256(chemin: Path) -> str:
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloc)
    return h.hexdigest()


def verifier_fichier(chemin: Path) -> int:
    """Vérifie que le gzip est lisible et a les bonnes colonnes. Renvoie le nb de lignes."""
    with gzip.open(chemin, "rt", encoding="utf-8") as f:
        entete = f.readline().strip().split(",")
        manquantes = COLONNES_ATTENDUES - set(entete)
        if manquantes:
            raise ValueError(f"Colonnes manquantes dans {chemin.name} : {sorted(manquantes)}")
        nb_lignes = sum(1 for _ in f)
    if nb_lignes == 0:
        raise ValueError(f"{chemin.name} ne contient aucune ligne de données")
    return nb_lignes


def telecharger(session: requests.Session, url: str, destination: Path,
                timeout: int, logger) -> None:
    tmp = destination.with_suffix(destination.suffix + ".part")
    logger.info("Téléchargement %s", url)
    with session.get(url, stream=True, timeout=timeout) as r:
        r.raise_for_status()  # lève une erreur si 404 ou si les reprises ont échoué
        with open(tmp, "wb") as f:
            for bloc in r.iter_content(chunk_size=1024 * 1024):
                f.write(bloc)
    tmp.replace(destination)  # renommage atomique


def collecter(config: dict, force: bool = False) -> list[Path]:
    logger = get_logger("collect_dvf", config["logs"]["dossier"])
    c = config["dvf"]
    dossier = Path(c["dossier_sortie"])
    dossier.mkdir(parents=True, exist_ok=True)
    session = creer_session(config["http"]["max_retries"], config["http"]["backoff_factor"])

    fichiers, erreurs = [], []
    for annee in c["annees"]:
        url = c["url_template"].format(annee=annee, departement=c["departement"])
        destination = dossier / f"dvf_{c['departement']}_{annee}.csv.gz"

        if destination.exists() and not force:
            logger.info("Déjà présent, on saute : %s", destination)
            fichiers.append(destination)
            continue

        try:
            telecharger(session, url, destination, config["http"]["timeout_s"], logger)
            nb_lignes = verifier_fichier(destination)
        except (requests.RequestException, ValueError, OSError) as e:
            logger.error("Échec pour l'année %s : %s", annee, e)
            destination.unlink(missing_ok=True)
            erreurs.append(annee)
            continue

        meta = {
            "source": "DVF géolocalisées (Etalab / DGFiP)",
            "url": url,
            "departement": c["departement"],
            "annee": annee,
            "telecharge_le": datetime.now(timezone.utc).isoformat(),
            "taille_octets": destination.stat().st_size,
            "sha256": sha256(destination),
            "nb_lignes": nb_lignes,
        }
        destination.with_suffix(".meta.json").write_text(
            json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
        logger.info("OK %s : %d lignes, %d octets", destination.name,
                    nb_lignes, meta["taille_octets"])
        fichiers.append(destination)

    if erreurs:
        # On échoue explicitement : Airflow marquera la tâche en erreur.
        raise RuntimeError(f"Collecte DVF incomplète, années en échec : {erreurs}")
    logger.info("Collecte DVF terminée : %d fichier(s)", len(fichiers))
    return fichiers


def main() -> None:
    parser = argparse.ArgumentParser(description="Collecte des fichiers DVF")
    parser.add_argument("--config", default="config/config.yaml")
    parser.add_argument("--force", action="store_true", help="retélécharger même si présent")
    args = parser.parse_args()
    try:
        collecter(charger_config(args.config), force=args.force)
    except RuntimeError:
        sys.exit(1)


if __name__ == "__main__":
    main()
