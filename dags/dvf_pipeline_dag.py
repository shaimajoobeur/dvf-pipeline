"""DAG Airflow d'orchestration de bout en bout du pipeline DVF."""
from datetime import datetime, timedelta
from pathlib import Path

from airflow import DAG
from airflow.operators.bash import BashOperator

PROJECT_DIR = Path(__file__).resolve().parents[1]

default_args = {
    "owner": "equipe-dvf",
    "depends_on_past": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=2),
}

with DAG(
    dag_id="dvf_pipeline_orchestration",
    description="Collecte DVF + Géocodage API, nettoyage, validation GX et anonymisation RGPD",
    default_args=default_args,
    start_date=datetime(2025, 1, 1),
    schedule="@monthly",
    catchup=False,
    tags=["dvf", "immobilier", "rgpd", "great_expectations"],
) as dag:

    collecte_dvf = BashOperator(
        task_id="collecte_fichier_dvf",
        bash_command="python -m src.collect.collect_dvf",
        cwd=str(PROJECT_DIR),
    )

    nettoyage_dvf = BashOperator(
        task_id="nettoyage_donnees_dvf",
        bash_command="python -m src.transform.clean_dvf",
        cwd=str(PROJECT_DIR),
    )

    geocodage_api = BashOperator(
        task_id="geocodage_geoplateforme_api",
        bash_command="python -m src.collect.geocode",
        cwd=str(PROJECT_DIR),
    )

    validation_qualite = BashOperator(
        task_id="controles_qualite_great_expectations",
        bash_command="python -m src.quality.validate",
        cwd=str(PROJECT_DIR),
    )

    ecriture_sortie_rgpd = BashOperator(
        task_id="anonymisation_et_ecriture_sortie",
        bash_command="python -m src.transform.anonymize",
        cwd=str(PROJECT_DIR),
    )

    controle_sortie_rgpd = BashOperator(
        task_id="controle_sortie_rgpd",
        bash_command="python -m src.quality.validate --suite sortie_rgpd",
        cwd=str(PROJECT_DIR),
    )

    collecte_dvf >> nettoyage_dvf >> geocodage_api >> validation_qualite >> ecriture_sortie_rgpd >> controle_sortie_rgpd