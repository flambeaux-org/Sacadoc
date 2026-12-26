Sacadoc
==================
- https://sacadoc.flambeaux.org/utilisateur/ -> Espace directeurs
- https://sacadoc.flambeaux.org/ -> Espace famille
- Python 3.10

## Tests

This project uses `pytest` for testing. The commands below are run from the `noethysweb/` subdirectory.

```bash
cd noethysweb

# Run the full test suite
pytest

# Run a single test file
pytest tests/unit/test_utils_update.py -v

# Run a single test by name
pytest tests/unit/test_utils_update.py -k test_suffixe_apres_version_simple -v
```

The test suite uses `--nomigrations --reuse-db` by default (configured in `pytest.ini`), so the test database schema is created once and reused across runs for speed. After changing a model, run once with `pytest --create-db`.

## Données de développement

Sur la prod, un superutilisateur ouvre `Outils > Utilitaires > Export anonymisé pour le développement` (ou lance
`python manage.py anonymiser export.zip`). L'archive ne contient ni noms, ni coordonnées, ni fichiers réels.
En local, après avoir déplacé l'éventuelle base existante :

```bash
python manage.py importer_anonymise sacadoc_anonymise.zip
python manage.py migrate
python manage.py createcachetable
```

L'archive ne contient aucune clé : l'import chiffre les champs avec la `SECRET_KEY` du poste. Celle de production ne doit
pas quitter le serveur. Tous les comptes ont le mot de passe `sacadoc-dev`.

Dates, montants et compositions de famille restent réels : ne pas diffuser l'archive hors de l'équipe.

## Publier une version

Le serveur exécute une image construite par GitHub Actions (`.github/workflows/build.yml`) et publiée sur
`ghcr.io/flambeaux-org/sacadoc`. Une version se publie en poussant un tag **annoté**, dont le message sert de
changelog (affiché dans « Mise à jour de l'application » et « Notes de versions ») :

```bash
git switch main && git pull
git tag -a 2027.01.15 -m "- Ajout de ...
- Correction de ..."
git push origin 2027.01.15
```

- Format du numéro : `1.3.5.7.8` (historique) ou calendaire `2027.01.15`. S'il y a plusieurs versions le même jour, ajouter
  `-1` à la deuxième (`2027.01.15-1`), `-2` à la troisième, etc.
  Toute version calendaire est considérée plus récente que les versions historiques.
- La CI lance les tests, construit et signe l'image, puis crée la release GitHub : la version n'est proposée
  aux administrateurs qu'une fois l'image disponible. Le texte de la release peut être corrigé ensuite sur GitHub.
- Le bouton « Mettre à jour maintenant » dépose une demande lue par un agent sur le serveur (voir flbx-ansible) : il télécharge
  l'image, sauvegarde la base, redémarre le conteneur et revient à la version précédente si le site ne répond plus.
- Une image `:main` est aussi construite à chaque push sur `main` (version `0.0.0`, jamais proposée en mise à jour).

Image locale : `podman build --build-arg SACADOC_VERSION=0.0.0 -t sacadoc .`
