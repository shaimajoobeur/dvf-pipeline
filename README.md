
# Projet DVF - Pipeline Data Engineering

## 1. Présentation

Construction d'un pipeline de données immobilières
à partir des données DVF du département 75 et de
l'API de géocodage de la Géoplateforme.

Objectif : produire un dataset propre permettant
ultérieurement d'entraîner un modèle d'estimation
du prix au mètre carré.

Aucun modèle de Machine Learning n'est construit.

## 2. Sources

- DVF : fichier CSV public.
- Géoplateforme : API de géocodage.

## 3. Architecture

1. Collecte des données.
2. Géocodage.
3. Nettoyage.
4. Minimisation RGPD.
5. Contrôles Great Expectations.
6. Export.
7. Versioning DVC.

## 4. Technologies

- Python
- Pandas
- Requests
- Great Expectations
- Apache Airflow
- DVC
- Git

## 5. Installation

pip install -r requirements.txt

## 6. Exécution

Exécuter le notebook :
notebooks/pipeline_dvf.ipynb

Puis lancer le pipeline :
dvc repro

## 7. Qualité

Les données sont contrôlées avec
Great Expectations.

Le rapport est enregistré dans reports/.

## 8. RGPD

Les informations précises de localisation,
les identifiants de mutation et les dates exactes
sont supprimés du dataset final.

Voir docs/registre_rgpd.md.

## 9. Versioning

Git versionne le code.
DVC versionne les données.

## 10. Limites

- Exclusion des mutations comportant plusieurs
  biens principaux.
- Qualité variable des adresses.
- Données manquantes dans DVF.
- Risque résiduel de réidentification à évaluer.
- Le dataset final n'est pas présenté comme
  anonymisé sans démonstration appropriée.
