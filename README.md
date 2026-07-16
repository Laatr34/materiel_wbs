# RoboStock — Gestion d'inventaire de matériel robotique

Application web complète (Flask + SQLite + Vanilla JS) pour gérer un
inventaire de matériel robotique : ajout, consultation, modification,
suppression, upload d'images, et exports PDF / Excel.

## Fonctionnalités

- **CRUD complet** sur le matériel (nom, référence auto-générée, description,
  type libre, image).
- **Upload d'images** avec aperçu, glisser-déposer, génération automatique de
  thumbnails pour la liste, et **archivage** (pas de suppression définitive)
  des images dans `static/uploads/deleted/` lors de la suppression d'un
  matériel.
- **Export PDF** de tout l'inventaire, mise en page professionnelle avec
  images, ainsi qu'une fiche PDF détaillée par matériel.
- **Export Excel (.xls)** avec les colonnes id, nom, référence, description,
  type.
- **Recherche** (nom / référence / description / type) et **filtre par
  type**.
- Interface **responsive**, validation des données côté client et serveur,
  gestion d'erreurs robuste.
- Une seule table SQLite (`materiel`), aucune dépendance externe (base de
  données, cache, etc.) à installer.

## Prérequis

- Python 3.9 ou supérieur
- pip

## Installation

```bash
# 1. Se placer dans le dossier du projet
cd robotinv

# 2. (Recommandé) Créer un environnement virtuel
python3 -m venv venv
source venv/bin/activate        # Sous Windows : venv\Scripts\activate

# 3. Installer les dépendances
pip install -r requirements.txt
```

## Lancement

```bash
python3 app.py
```

L'application est alors accessible sur : **http://127.0.0.1:5000**

Au premier lancement, la base de données SQLite (`inventaire.db`) et les
dossiers de stockage des images (`static/uploads/`,
`static/uploads/deleted/`, `static/uploads/thumbnails/`) sont créés
automatiquement.

> Le serveur intégré de Flask (`app.run(debug=True)`) est destiné au
> développement. Pour une mise en production, utilisez un serveur WSGI comme
> **Gunicorn** ou **Waitress** (voir section « Déploiement » ci-dessous).

## Structure du projet

```
robotinv/
├── app.py                     # Backend Flask : routes, logique métier, DB
├── requirements.txt           # Dépendances Python
├── inventaire.db              # Base SQLite (créée automatiquement)
├── templates/
│   └── index.html             # Page unique de l'application (SPA légère)
├── static/
│   ├── css/style.css          # Design system + styles
│   ├── js/app.js              # Logique frontend (fetch API, CRUD, UI)
│   └── uploads/
│       ├── <images>.jpg       # Images actives
│       ├── thumbnails/        # Miniatures générées automatiquement
│       └── deleted/           # Images archivées (matériel supprimé)
└── README.md
```

## Modèle de données (table unique `materiel`)

| Colonne            | Type    | Description                                   |
|---------------------|---------|------------------------------------------------|
| id                  | INTEGER | Clé primaire auto-incrémentée                  |
| nom                 | TEXT    | Nom du matériel (obligatoire)                  |
| reference           | TEXT    | Référence unique, générée automatiquement       |
| description         | TEXT    | Description libre                              |
| type                | TEXT    | Type saisi librement par l'utilisateur         |
| image               | TEXT    | Nom de fichier de l'image stockée sur le disque |
| date_creation       | TEXT    | Horodatage de création                         |
| date_modification   | TEXT    | Horodatage de dernière modification            |

## API disponible

| Méthode | Route                             | Description                              |
|---------|------------------------------------|-------------------------------------------|
| GET     | `/api/materiel`                    | Liste (paramètres `q`, `type` optionnels) |
| GET     | `/api/materiel/<id>`               | Détail d'un matériel                      |
| GET     | `/api/materiel/next-reference`     | Prochaine référence auto-générée          |
| POST    | `/api/materiel`                    | Créer un matériel (multipart/form-data)   |
| PUT     | `/api/materiel/<id>`               | Modifier un matériel                      |
| DELETE  | `/api/materiel/<id>`               | Supprimer un matériel (image archivée)    |
| GET     | `/api/export/pdf`                  | Export PDF de tout l'inventaire           |
| GET     | `/api/materiel/<id>/pdf`           | Fiche PDF détaillée d'un matériel         |
| GET     | `/api/export/excel`                | Export Excel (.xls) de tout l'inventaire  |

## Gestion des images

- Formats acceptés : `png`, `jpg`, `jpeg`, `gif`, `webp`, `bmp`.
- Chaque image est enregistrée sous un nom unique (UUID) pour éviter toute
  collision, avec génération automatique d'une thumbnail (300×300 max) pour
  un affichage rapide dans la liste d'inventaire.
- **Suppression = archivage** : lors de la suppression d'un matériel (ou du
  remplacement de son image), le fichier original est déplacé vers
  `static/uploads/deleted/` avec un préfixe horodaté, et n'est jamais effacé
  du disque.

## Déploiement en production (optionnel)

```bash
pip install gunicorn
gunicorn -w 4 -b 0.0.0.0:8000 app:app
```

Pensez à désactiver le mode debug (`app.run(debug=False)`) et à servir les
fichiers statiques via un reverse proxy (Nginx, par exemple) pour de
meilleures performances.

## Notes techniques

- Aucune limite de taille n'est imposée sur les fichiers uploadés, les PDF,
  les fichiers Excel ou le nombre de matériels, conformément au cahier des
  charges.
- La validation des données est effectuée à la fois côté client (attributs
  HTML5 + JS) et côté serveur (fonction `validate_materiel_data` dans
  `app.py`), qui reste la source de vérité en cas de contournement du
  formulaire.
- Le design suit la maquette fournie : champ `référence` grisé et en lecture
  seule, `nom` et `type` alignés sur une même ligne (le type étant un champ
  de saisie libre en accent bleu), `image` et `description` positionnés
  côte à côte en dessous.
