# Registre des traitements (minimal) — Pipeline DVF, brief E

> Projet pédagogique M2 Data & IA. Ce registre suit la structure de l'article 30 du RGPD.

## 1. Identification du traitement

| Rubrique | Contenu |
|---|---|
| Nom du traitement | Constitution d'un jeu de données d'entraînement pour estimer le prix au m² des logements |
| Responsable du traitement | Groupe projet (cadre pédagogique, M2 Data & IA) |
| Finalité | Produire un jeu de ventes immobilières nettoyé, géolocalisé à la maille de 500 m et pseudonymisé, permettant d'entraîner un modèle d'estimation du prix au m². **Aucune autre finalité** (pas de profilage, pas de recherche de personnes, pas de prospection). |
| Base légale | Intérêt légitime (art. 6.1.f RGPD) : estimer les prix de l'immobilier, dans la logique de transparence du marché qui justifie la publication de DVF (art. L112 A du Livre des procédures fiscales, décret n° 2018-1350). Mise en balance : les mesures ci-dessous réduisent fortement l'atteinte possible aux personnes. |
| Personnes concernées | Vendeurs et acquéreurs des biens vendus (non nommés dans DVF, mais identifiables indirectement) |

## 2. Données traitées

| Étape | Données | Caractère personnel |
|---|---|---|
| Entrée (DVF) | Adresse, références cadastrales (parcelle), date exacte, prix exact, surface, coordonnées de la parcelle | **Données personnelles indirectes** : une adresse et une date permettent de retrouver le vendeur |
| Géocodage (API Géoplateforme) | Adresse envoyée à l'API publique de l'IGN, coordonnées reçues | Idem. L'adresse est déjà publique dans DVF, aucune donnée nouvelle n'est transmise |
| **Sortie** | Identifiant pseudonymisé, trimestre, type de bien, arrondissement/commune, case de grille de 500 m, surface, pièces, terrain arrondi, prix au m² arrondi | **Données pseudonymisées** : risque de réidentification fortement réduit, mais non nul (voir §5). Elles restent donc soumises au RGPD |

## 3. Mesures appliquées dans le pipeline (`src/transform/anonymize.py`)

| Mesure | Détail | Contrôle automatique (`sortie_rgpd`) |
|---|---|---|
| Suppression | Adresse, numéro, voie, code postal, parcelle, coordonnées exactes (DVF et géocodage), libellé de l'API, **valeur foncière exacte** (sinon on retrouve la ligne dans DVF public) | Liste blanche exacte des colonnes autorisées |
| Pseudonymisation | `id_mutation` → `id_vente` = HMAC-SHA256 avec clé secrète (fichier `.secrets/`, exclu de Git) | Format hexadécimal de 16 caractères, unicité |
| Généralisation spatiale | Coordonnées ramenées au centre d'une case de 500 m | Colonnes `case_*` uniquement |
| Généralisation temporelle | Date → trimestre | Format `AAAAQn` |
| Arrondis | Prix au m² à 10 €, terrain à 10 m² | — |
| k-anonymat (k = 5) | Toute combinaison (case, trimestre, type de bien) contient au moins 5 ventes, sinon elle est supprimée | Taille de groupe ≥ 5 |

Choix des paramètres (mesuré sur Paris 2025) : le mois avec des cases de 250 m ne conservait que 34 % des ventes sous k = 5. Le trimestre avec des cases de 500 m en conserve 98 %. C'est le compromis retenu entre utilité pour le modèle et protection des personnes.

## 4. Conservation et accès

| Données | Durée de conservation | Accès |
|---|---|---|
| Fichiers bruts DVF et ventes géocodées (`data/raw`, `data/interim`) | Durée du projet. Suppression au plus tard 3 mois après la soutenance (fin mars 2027) | Membres du groupe uniquement, en local. **Jamais publiés sur Git** (`.gitignore`), versionnés par DVC sur un stockage privé |
| Clé de pseudonymisation (`.secrets/`) | Même durée que les données brutes, puis destruction (ce qui rend la pseudonymisation irréversible) | Responsable de l'étape RGPD |
| Sortie pseudonymisée (`data/output`) | 5 ans maximum, ce qui correspond à la profondeur d'historique de DVF | Membres du groupe et enseignant |
| Journaux (`logs/`) | Durée du projet | Membres du groupe. Ils ne contiennent pas d'adresses, sauf en cas d'échec de géocodage |

## 5. Risques résiduels et limites

- **Recoupement avec DVF public** : un attaquant qui connaît la surface, le trimestre et la zone d'un bien pourrait retrouver des candidats dans le fichier DVF public. Le k-anonymat et les arrondis limitent ce risque sans le supprimer. C'est pourquoi la sortie est considérée comme **pseudonymisée et non anonyme**.
- **Le k-anonymat ne protège pas de tout** : si les 5 ventes d'un groupe ont un prix très proche, on apprend le prix approximatif de chacune (attaque d'homogénéité). Une amélioration possible serait la l-diversité.
- **Obligations des conditions d'utilisation de DVF**, respectées par le pipeline :
  - aucune réidentification des personnes (art. R112 A-3 du LPF) ;
  - aucune indexation par les moteurs de recherche : les données ne sont pas publiées, le dépôt public ne contient que du code.

## 6. Droits des personnes

Les personnes peuvent exercer leurs droits d'accès, de rectification et d'opposition auprès de la DGFiP, producteur de DVF. Le pipeline repart du fichier DVF à chaque exécution : une rectification ou suppression faite à la source est donc reprise automatiquement à l'exécution suivante.
