# Pipeline DVF — Prix au m² des logements (Brief E)

Projet noté de Data Engineering — **M2 Data & IA, NEXA** (décembre 2026).

Ce pipeline produit un jeu de données propre, contrôlé et conforme au RGPD pour entraîner un modèle d'estimation du prix au m². Il ne construit pas le modèle lui-même : il part des transactions immobilières publiques (DVF) et les géocode via l'API Adresse.

## Résultats sur Paris (ventes 2025)

| Étape | Résultat |
| :--- | :--- |
| Lignes DVF téléchargées | 84 440 |
| Ventes après nettoyage | 27 203 (sur 40 811 ventes brutes) |
| Adresses géocodées | 17 649, 0 échec réseau, 99,83 % fiables |
| Distance médiane géocodage ↔ parcelle DVF | 16 m (97,5 % à moins de 150 m) |
| Contrôles qualité avant RGPD | 17 / 17 ✅ |
| Ventes dans le jeu final | 25 968 (95,5 % des ventes nettoyées) |
| Contrôles RGPD sur la sortie | 11 / 11 ✅ |

---

## Architecture

```text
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
```

Le même enchaînement est orchestré selon deux rôles complémentaires :

* **DVC (`dvc.yaml`)** versionne les données et ne relance que les étapes dont une dépendance a changé.
* **Airflow (`dags/dvf_pipeline.py`)** planifie l'exécution, surveille chaque tâche et relance automatiquement en cas d'échec.

---

## Structure du dépôt

```text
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
```

Ne sont jamais versionnés dans Git : `data/` (données personnelles, versionnées par DVC sur un stockage privé), `.secrets/` (clé de pseudonymisation) et `logs/`.

---

## Installation

Prérequis : **Python 3.10 ou plus récent** et **Git**.

### Windows (PowerShell)

```powershell
git clone [https://github.com/shaimajoobeur/dvf-pipeline.git](https://github.com/shaimajoobeur/dvf-pipeline.git)
cd dvf-pipeline
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m pytest -q tests        # 14 passed
```

> Si PowerShell refuse d'activer l'environnement, exécutez une seule fois : `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

### Linux / WSL

```bash
git clone [https://github.com/shaimajoobeur/dvf-pipeline.git](https://github.com/shaimajoobeur/dvf-pipeline.git)
cd dvf-pipeline
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q tests        # 14 passed
```

---

## Exécution

### Option 1 — Avec DVC (recommandée)

```bash
dvc repro
```

Le premier lancement prend environ **20 minutes**, dont environ 15 minutes pour géocoder les 17 649 adresses. Les exécutions suivantes prennent quelques secondes : DVC ignore les étapes inchangées et le cache de géocodage évite de rappeler l'API.

```bash
dvc repro            # 2e fois : « Data and pipelines are up to date »
dvc metrics show     # chiffres clés du nettoyage et du RGPD
dvc dag              # graphe des étapes
```

Pour sauvegarder les données sur un stockage distant ou privé hors du dépôt :

```bash
dvc remote add -d stockage <chemin/vers/un/dossier/privé>
dvc push
```

### Option 2 — Étape par étape

```bash
python -m src.collect.collect_dvf
python -m src.transform.clean_dvf
python -m src.collect.geocode
python -m src.quality.validate --suite ventes_geocodees
python -m src.transform.anonymize
python -m src.quality.validate --suite sortie_rgpd
```

### Option 3 — Avec Airflow (WSL ou Linux)

Airflow ne fonctionne pas nativement sous Windows : utilisez **WSL** ou **Linux**.

```bash
mkdir -p ~/airflow/dags
ln -s ~/dvf-pipeline/dags/dvf_pipeline.py ~/airflow/dags/
airflow dags test dvf_pipeline   # exécution complète en ligne de commande
airflow standalone               # interface web sur http://localhost:8080
```

Le DAG exécute les scripts avec l'interpréteur Python du projet (`.venv/bin/python`), distinct de celui d'Airflow. Les variables d'environnement `DVF_PROJET` et `DVF_PYTHON` permettent de personnaliser les chemins. La planification est réglée au **15 avril** et au **15 octobre**, après les deux mises à jour annuelles de DVF.

### Changer de département ou d'années

Modifiez `config/config.yaml` :

```yaml
dvf:
  departement: "75"
  annees: [2025]
```

Relancez ensuite `dvc repro` : DVC détecte la modification des paramètres et rejoue les étapes concernées.

---

## Sorties

| Fichier / Chemin | Contenu |
| :--- | :--- |
| `data/output/dvf_prix_m2.parquet` | Jeu final : une ligne par vente, cible `prix_m2` |
| `reports/stats_nettoyage.json`, `reports/stats_rgpd.json` | Nombre de lignes retirées à chaque filtre |
| `reports/qualite/*.md` | Rapports qualité lisibles |
| `gx/uncommitted/data_docs/local_site/index.html` | Rapport HTML great_expectations (Data Docs) |
| `logs/*.log` | Journal d'exécution de chaque étape |

**Colonnes du jeu final :** `id_vente`, `periode` (trimestre), `annee`, `type_local`, `code_commune`, `case_id`, `case_lat`, `case_lon`, `surface_reelle_bati`, `nombre_pieces_principales`, `surface_terrain`, `prix_m2`.

---

## Choix techniques

### Sources de données

* **DVF géolocalisées (Etalab) :** un fichier par département en UTF-8, plus léger et simple à traiter que le fichier national brut. Les coordonnées de la parcelle (centroïde) servent uniquement à contrôler la qualité du géocodage.
* **API de géocodage de la Géoplateforme (IGN) :** succède à l'API Adresse de la BAN. Chaque adresse est interrogée individuellement avec un filtre sur le `code_commune`. Elle est jugée fiable si son score est supérieur ou égal à `0,5` et si la précision atteint au moins le niveau de la rue (et non de la simple commune).

### Robustesse de la collecte

* **Reprises automatiques :** gestion des codes `429` et `5xx` ainsi que des erreurs réseau avec attente exponentielle.
* **Écriture atomique :** écriture dans un fichier temporaire (`.part`) suivie d'un renommage afin d'éviter les fichiers tronqués.
* **Idempotence :** un fichier déjà présent n'est pas retéléchargé.
* **Cache persistant :** le cache de géocodage est écrit ligne par ligne pour reprendre après interruption, et marqué `persist` dans DVC afin d'éviter toute suppression.
* **Seuil d'erreur :** si plus de 5 % des appels échouent, l'étape s'interrompt en erreur.

### Nettoyage

* **Unicité par vente :** DVF comporte une ligne par local ou parcelle et répète le prix global sur chaque ligne. Les données sont regroupées par `id_mutation` en ne conservant que les ventes d'un seul logement (une dépendance type garage ou cave est acceptée, mais pas plusieurs logements ni un local commercial, le prix n'étant alors pas attribuable au logement).
* **Filtrage des valeurs aberrantes :** double filtrage avec des bornes larges (`500` à `25 000 €/m²`), puis méthode IQR par commune (un prix normal en zone rurale pouvant être atypique à Paris).

### Qualité (`great_expectations` 1.x)

* Règles déclarées en code et versionnées avec le projet.
* Deux suites de validation : `ventes_geocodees` (17 contrôles) et `sortie_rgpd` (11 contrôles).
* Contrôle géospatial indépendant : au moins **90 %** des ventes géocodées doivent se situer à moins de **150 m** du centroïde de la parcelle DVF.
* Tout échec interrompt le pipeline avec un code de sortie `1` ; Airflow ne relance pas automatiquement ces tâches de validation.

### Conformité RGPD

Pour le détail complet, voir [`docs/registre_rgpd.md`](docs/registre_rgpd.md).

| Mesure | Détail |
| :--- | :--- |
| **Suppression** | Adresse, parcelle, coordonnées exactes, prix total exact |
| **Pseudonymisation** | HMAC-SHA256 de `id_mutation` avec une clé secrète stockée hors du dépôt |
| **Généralisation** | Maille de 500 m, trimestre, prix arrondi à `10 €`, terrain arrondi à `10 m²` |
| **k-anonymat** | `k = 5` sur le triplet `(case, trimestre, type de bien)` |
| **Contrôle de schéma** | Liste blanche stricte des colonnes autorisées en sortie |

Le calibrage repose sur le taux de conservation sous contrainte `k = 5` : un découpage mensuel avec des mailles de 250 m ne conservait que **34 %** des ventes, contre **98 %** avec le trimestre et des mailles de 500 m.

---

## Limites

* **Pseudonymisation ≠ anonymisation :** un recoupement avec les données DVF publiques (via surface, trimestre et zone) reste envisageable ; le jeu de données demeure donc soumis au RGPD.
* **Attaque d'homogénéité :** le k-anonymat (`k = 5`) ne protège pas si les transactions d'un même groupe ont des prix très proches (une métrique de type *l-diversité* constituerait une amélioration).
* **Couverture géographique et temporelle :** les fichiers DVF excluent l'Alsace-Moselle et Mayotte, et ce pipeline n'a été validé que sur Paris pour l'année 2025.
* **Périmètre des biens :** l'exclusion des ventes multi-logements et des locaux mixtes réduit la représentativité du jeu final pour ces typologies.
* **Seuils calibrés localement :** les bornes de prix, la distance de 150 m et le seuil IQR ont été ajustés sur Paris et sont à réévaluer pour d'autres territoires.
* **Projection géographique simplifiée :** le maillage repose sur une projection approchée avec une latitude de référence de `46,5°`, ce qui déforme légèrement les cellules loin de cette latitude.
* **Temps de géocodage initial :** environ 15 minutes pour Paris à 20 requêtes/seconde ; un périmètre plus large ou pluri-annuel allongera cette phase.
* **Stockage DVC local :** sans remote partagé et privé (par exemple un serveur de l'école), chaque membre doit régénérer les données localement.
* **Absence de modèle prédictif :** conformément au cadrage du brief, le livrable s'arrête au jeu de données prêt pour l'entraînement.

---

## Tests

```bash
python -m pytest -q tests
```

La suite de **14 tests** couvre :
* les reprises et l'idempotence de la collecte (via un serveur simulé),
* les règles de nettoyage des mutations et des valeurs aberrantes,
* le fonctionnement du cache de géocodage,
* l'échec attendu des contrôles qualité sur des données corrompues,
* l'absence de colonnes identifiantes en sortie et le respect du k-anonymat.

---

## Contributions

Consultez [`CONTRIBUTIONS.md`](CONTRIBUTIONS.md).
