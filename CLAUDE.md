# CLAUDE.md

Sacadoc is the Flambeaux fork of Noethysweb: a Django 3.2 / Python 3.10 application that manages activities, families, billing and accounting. Production: `sacadoc.flambeaux.org`.

The Django project is in the `noethysweb/` subdirectory. Run every `manage.py` command from there.

## Setup

Dependencies are pinned in `requirements.txt` (application) and `requirements_test.txt` (tests, lint). A move to a uv project (`pyproject.toml` + `uv.lock`) is planned; until it is merged, the requirements files are what CI and the production image install, so dependency changes go there.

From the repo root. uv 0.14 cannot install `django-datatable-view` (astral-sh/uv#23678), hence the 0.13 pin:

```bash
uvx uv@0.13 venv --python 3.10
uvx uv@0.13 pip install -r requirements.txt -r requirements_test.txt
source .venv/bin/activate
playwright install chromium    # only for the E2E tests

echo 'DEBUG = True' > noethysweb/noethysweb/settings_production.py    # gitignored; don't overwrite an existing one

cd noethysweb
python manage.py migrate
python manage.py createcachetable
python manage.py update_permissions
python manage.py import_defaut    # default data, new database only
python manage.py createsuperuser  # login uses the email, not the username
python manage.py runserver
```

`settings.py` has `DEBUG = False`; without the override, `runserver` serves no static files.

When working on a copy of real data, set `SACADOC_FORCE_EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend`. The app picks its mail server from the database, so setting `EMAIL_BACKEND` alone does not stop real emails.

## Tests

```bash
pytest                                         # everything; from the repo root or noethysweb/
pytest noethysweb/tests/unit                   # one directory, from the repo root
HEADLESS=1 pytest noethysweb/tests/portail/e2e # Playwright; opens a visible browser without HEADLESS=1
HEADLESS=1 pytest -n auto --ignore=noethysweb/tests/portail/e2e # from the repo root: in parallel, one database per worker
```

- The schema is built from the models (`--nomigrations`) and reused (`--reuse-db`). After changing a model, run once with `--create-db`.
- Because migrations don't run, no menu `Permission` rows exist in the test database: create the ones a test needs.
- `noethysweb/test.sqlite3` is tracked and every run modifies it: don't commit it. `TEST_DB_NAME=other.sqlite3` uses another file, which is also required to run two pytest processes at once.
- Factories are in `tests/unit/factories.py`, portal fixtures in `tests/portail/conftest.py`, browser login in `tests/conftest.py` (`auto_login_user`).
- `xfail` tests marked `BUG` document known bugs. Don't weaken an assertion to make a test pass.

CI also runs `python manage.py makemigrations --check --dry-run` and applies all migrations to an empty database.

Ruff is available but not enforced, and most existing files don't pass. Don't reformat files or fix unrelated lint in a feature or bug-fix PR.

### Every feature needs a test

When you create or modify a feature, make sure a test covers the new behaviour, in the same PR:

- Look for an existing test first. If one covers the feature, update it when the behaviour changes; otherwise write one.
- Put it in the matching directory under `noethysweb/tests/`, and reuse the existing factories and fixtures.
- Run it and check that it passes before finishing.

## Architecture

| URL prefix (setting) | Interface | Who |
|---|---|---|
| `utilisateur/` (`URL_BUREAU`) | Staff back office | `user.categorie == "utilisateur"` |
| `administrateur/` (`URL_GESTION`) | Django admin | `is_staff` |
| root (`URL_PORTAIL`) | Family portal, app `portail` | `user.categorie == "famille"` |

Prefixes can be changed in production and the portal can be disabled (`PORTAIL_ACTIF`): use `reverse()`, never hardcoded paths.

Almost all models are in `core/models.py`, whichever app uses them. Code is in French (names, comments, UI text), with methods often written `Get_xxx`: follow the surrounding file.

### Back-office views

Pages extend `core/views/crud.py` (`Liste`, `Ajouter`, `Modifier`, `Supprimer`, `Supprimer_plusieurs`...) or `CustomView` in `core/views/base.py`.

### Access control

Three separate checks; a view usually needs all of them:

1. **User type.** `CustomView` handles it for class-based pages. Function views need a decorator from `core/decorators.py`: `@secure_ajax` (back-office AJAX), `@secure_utilisateur` (back-office, non-AJAX) or `@secure_ajax_portail` (portal AJAX).
2. **Permission.** `CustomView` checks `core.<menu_code>`, but a view with no `menu_code` gets no permission check. The decorators never check permissions: do it in the view.
3. **Data ownership.** Users only see their own structures: filter with `Get_condition_structure()` in class-based views, and check object ids received from the request. Portal views must check that the object belongs to the logged-in family.

### Adding a menu entry or permission

Permissions are generated from the menu (`core/views/menu.py`) by `core/utils/utils_permissions.py`. Pages outside the menu are declared by hand in that second file. After a change:

1. Run `makemigrations`: the list is part of `Utilisateur.Meta`, so CI fails without it.
2. That migration does not create the permission row. `python manage.py update_permissions` does, and production runs it at startup.
3. If existing users must receive the permission, add a data migration (example: `core/migrations/0278_affecter_permission_questions_standards.py`).

### Things to know

- **Database:** production is SQLite. There is a single writer at a time, `select_for_update()` does nothing, and long write transactions cause "database is locked" errors.
- **Dates:** `USE_TZ = False`, so use naive datetimes.
- **User-entered formulas:** evaluate them with `core/utils/utils_expression.py`, never `eval()`.
- **Personal data:** the database holds children's medical and family data. Don't put real data in tests, fixtures, logs or issues.
- **Documents:** PDFs use ReportLab (`core/utils/utils_impression.py`, templates in `utils_modeles_documents.py`), Word merges `utils_fusion_word.py`, Excel exports `xlsxwriter`.

## Pull requests

- Write the title and description in French, and keep them concise: what changes and why.
- Include a screenshot of every page created or modified, taken with test data only (no real people). Attach it with `gh pr create --attach './page.png#Description'` (also on `gh pr edit` and `gh pr comment`; needs gh 2.99.0 or later).

## Settings and releases

- Shared settings go in `settings.py`. `settings_production.py` (gitignored, template in `settings_production_modele.py`) only holds secrets and server-specific values.
- Production runs the container image built by CI from `Containerfile`. `tools/run.sh` applies migrations at startup, so migrations must work on existing production data.
- Pushing a version tag publishes a release that administrators can install. Only do it when explicitly asked; see "Publier une version" in `README.md`.
