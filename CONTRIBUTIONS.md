# Répartition des contributions
 
Ce document détaille les contributions de chaque membre de l'équipe sur le projet `dvf-pipeline`. Chaque membre a travaillé sur une branche Git dédiée avant intégration sur `main`.
 
## Shaima Joobeur ('Shaima')
- **Architecture & Utilitaires** : structuration initiale du dépôt, utilitaires HTTP avec reprises/backoff (`src/utils/http.py`) et journalisation (`src/utils/logging_config.py`).
- **Collecte & Transformation** : collecte des fichiers DVF Etalab (`src/collect/collect_dvf.py`), géocodage via l'API Géoplateforme (`src/collect/geocode.py`) et nettoyage statistique (`src/transform/clean_dvf.py`).
- **Qualité & RGPD** : contrôles automatisés avec Great Expectations (`src/quality/validate.py`, `gx/`), anonymisation et garantie de k-anonymat (`src/transform/anonymize.py`), registre RGPD (`docs/registre_rgpd.md`).
- **Versioning DVC & Tests** : configuration du pipeline reproductible DVC (`dvc.yaml`) et écriture des tests unitaires (`tests/`).
 
## Mehdi Guedider (`branche_mehdi`)
- **Orchestration Airflow** : conception et implémentation du DAG Apache Airflow (`dags/dvf_pipeline_dag.py`) orchestrant la collecte, le nettoyage, le géocodage, les contrôles qualité et l'écriture de la sortie anonymisée.
- **Configuration** : paramétrage de l'environnement et de la configuration du projet (`config/config.yaml`).
 
## Moufdi Belbouab ('b_Moufdi')
- **Documentation projet (`README.md`)** : rédaction de la documentation d'installation, d'exécution de bout en bout, des choix techniques et des limites du pipeline.
- **Configuration** : participation au paramétrage de la configuration du projet (`config/config.yaml`).
