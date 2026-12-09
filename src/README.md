Pipeline DVF — Prix au m² des logements (brief E)
Projet noté de Data Engineering, M2 Data & IA, NEXA (décembre 2026).

Ce pipeline produit un jeu de données propre, contrôlé et conforme au RGPD pour entraîner un modèle d'estimation du prix au m². Il ne construit pas le modèle lui-même. Il part des transactions immobilières publiques (DVF) et les géocode avec l'API Adresse.

Résultat sur Paris, ventes 2025 :

Étape	Résultat
Lignes DVF téléchargées	84 440
Ventes après nettoyage	27 203 (sur 40 811 ventes brutes)
Adresses géocodées	17 649, 0 échec réseau, 99,83 % fiables
Distance médiane géocodage ↔ parcelle DVF	16 m (97,5 % à moins de 150 m)
Contrôles qualité avant RGPD	17 / 17 ✅
Ventes dans le jeu final	25 968 (95,5 % des ventes nettoyées)
Contrôles RGPD sur la sortie	11 / 11 ✅
Architecture
Copier
  Fichier DVF (data.gouv.fr)          API Adresse (Géoplateforme IGN)
            │                                    │
            ▼                                    │
   1. collect_dvf ──► 2. clean_dvf ──► 3. geocode ◄┘
                                          │
                                          ▼
                               4. validate (ventes_geocodees)   ← 17 contrôles GX
                                          │
                                          ▼
                               5. anonymize (RGPD)
                                          │
                                          ▼
                               6. validate (sortie_rgpd)        ← 11 contrôles GX
                                          │
                                          ▼
                          data/output/dvf_prix_m2.parquet
Le même enchaînement est décrit deux fois, avec deux rôles différents :

DVC (dvc.yaml) versionne les données et ne relance que les étapes dont une dépendance a changé ;
Airflow (dags/dvf_pipeline.py) planifie l'exécution, surveille chaque tâche et relance en cas d'échec.
Structure du dépôt
Copier
dvf-pipeline/
├── config/config.yaml          # TOUS les paramètres (département, années, seuils, RGPD)
├── src/
│   ├── collect/
│   │   ├── collect_dvf.py      # 1. téléchargement DVF (reprises, écriture atomique, métadonnées)
│   │   └── geocode.py          # 3. géocodage API (cache, limite de débit, reprises)
│   ├── transform/
│   │   ├── clean_dvf.py        # 2. une ligne par vente, prix au m², valeurs aberrantes
│   │   └── anonymize.py        # 5. suppression, pseudonymisation, généralisation, k-anonymat
│   ├── quality/validate.py     # 4 et 6. suites great_expectations + rapports
│   └── utils/                  # journalisation, session HTTP avec reprises
├── dags/dvf_pipeline.py        # DAG Airflow
├── dvc.yaml / dvc.lock         # pipeline DVC et empreintes des données
├── gx/                         # configuration great_expectations
├── reports/                    # métriques et rapports qualité (versionnés)
├── docs/
│   ├── registre_rgpd.md        # registre des traitements
│   └── captures/               # captures DVC, great_expectations, Airflow
└── tests/                      # 14 tests pytest
Ne sont jamais dans Git : data/ (données personnelles, versionnées par DVC sur un stockage privé), .secrets/ (clé de pseudonymisation), logs/.

Installation
Prérequis : Python 3.10 ou plus récent, et Git.

Windows (PowerShell) :

powershell
Copier
git clone https://github.com/shaimajoobeur/dvf-pipeline.git
cd dvf-pipeline
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m pytest -q tests        # 14 passed
Linux / WSL :

bash
Copier
git clone https://github.com/shaimajoobeur/dvf-pipeline.git
cd dvf-pipeline
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q tests        # 14 passed
Si PowerShell refuse d'activer l'environnement, lancer une fois Set-ExecutionPolicy -Scope CurrentUser RemoteSigned.

Exécution de bout en bout
Option 1 — avec DVC (recommandée)
bash
Copier
dvc repro
Le premier lancement prend environ 20 minutes, dont environ 15 pour géocoder les 17 649 adresses. Les lancements suivants prennent quelques secondes : DVC saute les étapes inchangées, et le cache de géocodage évite tout nouvel appel à l'API.

bash
Copier
dvc repro            # 2e fois : « Data and pipelines are up to date »
dvc metrics show     # chiffres clés du nettoyage et du RGPD
dvc dag              # graphe des étapes
Pour sauvegarder les données sur un stockage hors du dépôt :

bash
Copier
dvc remote add -d stockage <chemin/vers/un/dossier/privé>
dvc push
Option 2 — étape par étape
bash
Copier
python -m src.collect.collect_dvf
python -m src.transform.clean_dvf
python -m src.collect.geocode
python -m src.quality.validate --suite ventes_geocodees
python -m src.transform.anonymize
python -m src.quality.validate --suite sortie_rgpd
Option 3 — avec Airflow (WSL ou Linux)
Airflow ne fonctionne pas nativement sous Windows : il faut l'utiliser dans WSL.

bash
Copier
mkdir -p ~/airflow/dags
ln -s ~/dvf-pipeline/dags/dvf_pipeline.py ~/airflow/dags/
airflow dags test dvf_pipeline   # exécution complète en ligne de commande
airflow standalone               # interface sur http://localhost:8080
Le DAG lance les scripts avec le Python du projet (.venv/bin/python), séparé de celui d'Airflow. Les variables DVF_PROJET et DVF_PYTHON permettent de changer les chemins. Il est planifié le 15 avril et le 15 octobre, après les deux mises à jour annuelles de DVF.

Changer de département ou d'années
Tout se règle dans config/config.yaml :

yaml
Copier
dvf:
  departement: "75"
  annees: [2025]
Puis relancer dvc repro. DVC détecte le changement de paramètre et relance toute la chaîne.

Sorties
Fichier	Contenu
data/output/dvf_prix_m2.parquet	Jeu final : une ligne par vente, cible prix_m2
reports/stats_nettoyage.json, reports/stats_rgpd.json	Nombre de lignes retirées à chaque filtre
reports/qualite/*.md	Rapports qualité lisibles
gx/uncommitted/data_docs/local_site/index.html	Rapport HTML great_expectations (Data Docs)
logs/*.log	Journal de chaque étape
Colonnes du jeu final : id_vente, periode (trimestre), annee, type_local, code_commune, case_id, case_lat, case_lon, surface_reelle_bati, nombre_pieces_principales, surface_terrain, prix_m2.

Choix techniques
Sources

DVF géolocalisées (Etalab) : un fichier par département, en UTF-8, plus simple à traiter que le fichier brut national. On ne garde ses coordonnées (centroïde de la parcelle) que pour contrôler notre géocodage.
API de géocodage de la Géoplateforme (IGN) : elle a repris l'API Adresse de la BAN. On l'appelle adresse par adresse, en filtrant par code commune. Une adresse est jugée fiable si son score est d'au moins 0,5 et si elle est trouvée au moins à la rue (pas seulement à la commune).
Robustesse de la collecte

Les reprises automatiques (codes 429 et 5xx, erreurs réseau) utilisent une attente exponentielle.
Les fichiers sont écrits de façon atomique (.part puis renommage) : jamais de fichier à moitié écrit.
Les étapes sont idempotentes : un fichier déjà présent n'est pas retéléchargé.
Le cache de géocodage est écrit ligne par ligne : après une coupure, on reprend là où on s'était arrêté. DVC le marque persist pour ne jamais l'effacer.
Si plus de 5 % des appels échouent, l'étape s'arrête en erreur.
Nettoyage

DVF contient une ligne par local ou parcelle, et le prix total est répété sur chaque ligne. On regroupe donc par id_mutation et on garde les ventes d'un seul logement : un garage ou une cave est accepté, mais pas deux appartements ni un local commercial, car le prix ne serait pas attribuable au logement.
Les valeurs aberrantes sont retirées en deux temps : des bornes larges (500 à 25 000 €/m²), puis la méthode IQR par commune. Un prix normal en zone rurale serait aberrant à Paris.
Qualité (great_expectations 1.x)

Les règles sont écrites en code, donc versionnées avec le pipeline.
Deux suites : ventes_geocodees (17 contrôles) et sortie_rgpd (11 contrôles).
Un contrôle indépendant compare notre géocodage à la parcelle DVF : au moins 90 % des ventes doivent être à moins de 150 m.
Un contrôle en échec arrête le pipeline (code de sortie 1). Airflow ne retente pas ces tâches.
RGPD (détail dans docs/registre_rgpd.md)

Mesure	Détail
Suppression	Adresse, parcelle, coordonnées exactes, prix total exact
Pseudonymisation	HMAC-SHA256 de id_mutation, avec une clé secrète hors du dépôt
Généralisation	Case de grille de 500 m, trimestre, prix arrondi à 10 €, terrain arrondi à 10 m²
k-anonymat	k = 5 sur (case, trimestre, type de bien)
Contrôle	Liste blanche exacte des colonnes autorisées en sortie
Les paramètres ont été choisis en mesurant la part de ventes gardées sous k = 5. Avec le mois et des cases de 250 m, on n'en gardait que 34 %. Avec le trimestre et des cases de 500 m, on en garde 98 %.

Limites
Pseudonymisé, pas anonyme : la sortie pourrait être recoupée avec DVF public à partir de la surface, du trimestre et de la zone. Elle reste donc soumise au RGPD.
Le k-anonymat ne protège pas de tout : si les ventes d'un groupe ont des prix proches, on apprend le prix approximatif de chacune (attaque d'homogénéité). La l-diversité serait une amélioration.
Couverture de DVF : le fichier exclut l'Alsace-Moselle et Mayotte. Le pipeline n'a été testé que sur Paris en 2025.
Sélection des ventes : en excluant les ventes de plusieurs logements et les locaux mixtes, on écarte certains biens. Le modèle sera moins fiable pour ces cas.
Seuils fixés à la main : les bornes de prix, la distance de 150 m et le seuil IQR ont été calibrés sur Paris. Ils seraient à vérifier pour un autre département.
Grille approximative : on utilise une projection simple, avec une latitude de référence de 46,5°. Les cases ne sont pas parfaitement carrées loin de cette latitude.
Géocodage lent au premier lancement : environ 15 minutes pour Paris, à 20 requêtes par seconde. Un département plus grand ou plusieurs années demanderaient plus de temps.
Stockage DVC local : chaque membre régénère les données chez lui. Un stockage partagé et privé, par exemple un serveur de l'école, serait nécessaire en équipe.
Pas de modèle : comme demandé dans le sujet, le pipeline livre le jeu de données, pas l'estimation.
Tests
bash
Copier
python -m pytest -q tests
Les 14 tests couvrent :

les reprises et l'idempotence de la collecte, testées avec un faux serveur ;
les règles de nettoyage ;
le cache du géocodage ;
l'échec des contrôles sur des données abîmées ;
l'absence de colonnes identifiantes en sortie et le respect du k-anonymat.
Contributions
