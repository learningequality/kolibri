# syntax=docker/dockerfile:1
FROM python:3.12-trixie

RUN apt-get update && \
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends gettext git-lfs iproute2 && \
  rm -rf /var/lib/apt/lists/*

RUN mkdir -p /etc/apt/keyrings && \
  (curl -fsSL https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key | gpg --dearmor -o /etc/apt/keyrings/nodesource.gpg) && \
  (echo "deb [signed-by=/etc/apt/keyrings/nodesource.gpg] https://deb.nodesource.com/node_20.x nodistro main" > /etc/apt/sources.list.d/nodesource.list) && \
  apt-get update && apt-get install -y nodejs && \
  rm -rf /var/lib/apt/lists/* && \
  corepack enable

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /usr/local/bin/

ENV UV_PYTHON_DOWNLOADS=never UV_PYTHON_PREFERENCE=only-system

ENV HOME=/opt/home \
  VIRTUAL_ENV=/opt/venv \
  UV_PROJECT_ENVIRONMENT=/opt/venv \
  UV_CACHE_DIR=/opt/uv-cache \
  COREPACK_HOME=/opt/corepack \
  COREPACK_ENABLE_DOWNLOAD_PROMPT=0 \
  npm_config_store_dir=/opt/pnpm-store \
  npm_config_cache_dir=/opt/pnpm-cache \
  npm_config_state_dir=/opt/pnpm-state \
  PREK_HOME=/opt/prek
ENV PATH=/opt/venv/bin:$PATH \
  LC_ALL=C.UTF-8 LANG=C.UTF-8 \
  KOLIBRI_HOME=/kolibri \
  KOLIBRI_DEV_CACHE=/cache

COPY docker/dev/share-with-any-uid.sh /usr/local/bin/share-with-any-uid
RUN mkdir "$HOME" "$KOLIBRI_HOME" "$KOLIBRI_DEV_CACHE" && chmod 777 "$KOLIBRI_HOME" "$KOLIBRI_DEV_CACHE"

WORKDIR /workspace

# The worktree mount hides /workspace, so only the pnpm store and the venv's third-party packages
# are kept; the entrypoint installs the workspace packages from them.
# Podman fills a new volume from the image's directory and chowns only the top of it, so
# node_modules has to be empty and writable here.
RUN --mount=type=bind,source=package.json,target=package.json \
  --mount=type=bind,source=pnpm-lock.yaml,target=pnpm-lock.yaml \
  --mount=type=bind,source=pnpm-workspace.yaml,target=pnpm-workspace.yaml \
  pnpm fetch && rm -rf node_modules && mkdir -m 777 node_modules && share-with-any-uid /opt

RUN --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
  --mount=type=bind,source=uv.lock,target=uv.lock \
  uv sync --frozen --no-install-workspace --all-packages --group dev --extra postgres --extra storages && \
  share-with-any-uid /opt

# prek refuses to run outside a git repository; the build context has no .git.
RUN --mount=type=bind,source=.pre-commit-config.yaml,target=/tmp/pre-commit-config.yaml \
  repo="$(mktemp -d)" && \
  cp /tmp/pre-commit-config.yaml "$repo/.pre-commit-config.yaml" && \
  git -C "$repo" init -q && \
  prek --cd "$repo" install-hooks && \
  rm -rf "$repo" "$HOME/.cache/go-build" "$PREK_HOME/cache" && \
  share-with-any-uid /opt

# git refuses a repository another uid owns, and compose runs as root over the host's checkout.
RUN git config --system --add safe.directory '*'

COPY docker/dev/entrypoint.sh /usr/local/bin/kolibri-dev-entrypoint
COPY docker/dev/serve.sh /usr/local/bin/kolibri-dev-serve
ENTRYPOINT ["kolibri-dev-entrypoint"]
CMD ["kolibri-dev-serve"]
