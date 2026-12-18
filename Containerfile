# Image de production de Sacadoc, construite par .github/workflows/build.yml.
# Le code est dans l'image ; les données (base, media), les fichiers statiques exposés au WAF,
# les logs et settings_production.py sont montés par l'hôte (voir flbx-ansible).

ARG PYTHON_IMAGE=python:3.10-slim-trixie

# --- Dépendances Python, compilées avec les outils de build ---
FROM ${PYTHON_IMAGE} AS builder

# uv 0.13: 0.14 fails to install django-datatable-view (astral-sh/uv#23678)
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /bin/uv

RUN apt-get update && \
    apt-get install -y --no-install-recommends build-essential pkg-config default-libmysqlclient-dev libcairo2-dev && \
    rm -rf /var/lib/apt/lists/*

ENV UV_COMPILE_BYTECODE=1 \
    UV_NO_CACHE=1 \
    UV_PYTHON_DOWNLOADS=never \
    VIRTUAL_ENV=/opt/venv

COPY requirements.txt /tmp/requirements.txt
RUN uv venv "$VIRTUAL_ENV" --python /usr/local/bin/python3 && \
    uv pip install -r /tmp/requirements.txt 'setuptools<82'

# --- Image finale, sans les outils de build ---
FROM ${PYTHON_IMAGE}

# libgl1 et libglib2.0 : opencv (import de photos) ; libcairo2 : pycairo ; libmariadb3 : mysqlclient
RUN apt-get update && \
    apt-get install -y --no-install-recommends libcairo2 libmariadb3 libgl1 libglib2.0-0t64 && \
    rm -rf /var/lib/apt/lists/*

ENV VIRTUAL_ENV=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
COPY . .

# Fichiers statiques collectés à la construction, copiés vers le volume partagé avec le WAF au démarrage
RUN cd noethysweb && \
    SACADOC_STATIC_ROOT=/app/static-build python manage.py collectstatic --noinput -v 0 && \
    rm -f /app/debug.log /app/debug_json.log

ARG SACADOC_VERSION=0.0.0
ENV SACADOC_VERSION=${SACADOC_VERSION}
LABEL org.opencontainers.image.version=${SACADOC_VERSION}

EXPOSE 8012
CMD ["/app/tools/run.sh"]
