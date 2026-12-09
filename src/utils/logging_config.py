"""Journalisation commune à tout le pipeline.

Chaque étape écrit à la fois dans la console et dans logs/<etape>.log,
avec l'horodatage, le niveau et le module : c'est la "journalisation"
demandée par le livrable 1.
"""
import logging
from pathlib import Path


def get_logger(nom: str, dossier_logs: str = "logs") -> logging.Logger:
    Path(dossier_logs).mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(nom)
    if logger.handlers:          # évite les doublons si on l'appelle deux fois
        return logger
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s")

    console = logging.StreamHandler()
    console.setFormatter(fmt)
    fichier = logging.FileHandler(Path(dossier_logs) / f"{nom}.log", encoding="utf-8")
    fichier.setFormatter(fmt)

    logger.addHandler(console)
    logger.addHandler(fichier)
    return logger
