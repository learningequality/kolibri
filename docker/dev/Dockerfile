# syntax=docker/dockerfile:1
FROM python:3.12-trixie

RUN apt-get update && \
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends gettext git-lfs iproute2 && \
  rm -rf /var/lib/apt/lists/*

COPY --from=node:20-trixie-slim /usr/local /usr/local
# The copied yarn link dangles, so a plain `corepack enable` fails.
RUN corepack enable pnpm

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /usr/local/bin/

ENV HOME=/opt/home \
  UV_PROJECT_ENVIRONMENT=/opt/venv \
  npm_config_store_dir=/opt/pnpm-store \
  KOLIBRI_HOME=/kolibri
ENV PATH=/opt/venv/bin:$PATH

# agent-containers runs the image as the invoking uid, or on rootless docker as root with
# --cap-drop=ALL, so neither owns what the build wrote.
RUN mkdir -m 777 "$HOME" "$KOLIBRI_HOME" /cache

WORKDIR /workspace

# The worktree mount hides /workspace, so only the pnpm store and the venv's third-party packages
# are kept; the entrypoint installs the workspace packages from them.
# Podman fills a new volume from the image's directory and chowns only the top of it, so
# node_modules has to be empty and writable here.
RUN --mount=type=bind,source=package.json,target=package.json \
  --mount=type=bind,source=pnpm-lock.yaml,target=pnpm-lock.yaml \
  --mount=type=bind,source=pnpm-workspace.yaml,target=pnpm-workspace.yaml \
  pnpm fetch && rm -rf node_modules && mkdir -m 777 node_modules && \
  chmod -R a+rwX "$HOME" "$npm_config_store_dir"

RUN --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
  --mount=type=bind,source=uv.lock,target=uv.lock \
  uv sync --frozen --no-install-workspace --all-packages --group dev --extra postgres --extra storages && \
  chmod -R a+rwX "$UV_PROJECT_ENVIRONMENT" "$HOME/.cache/uv"

# prek refuses to run outside a git repository; the build context has no .git.
RUN --mount=type=bind,source=.pre-commit-config.yaml,target=/tmp/pre-commit-config.yaml \
  repo="$(mktemp -d)" && \
  cp /tmp/pre-commit-config.yaml "$repo/.pre-commit-config.yaml" && \
  git -C "$repo" init -q && \
  prek --cd "$repo" install-hooks && \
  rm -rf "$repo" "$HOME/.config" "$HOME/.cache/go-build" "$HOME/.cache/prek/cache" && \
  chmod -R a+rwX "$HOME/.cache/prek"

# git refuses a repository another uid owns, and compose runs as root over the host's checkout.
RUN git config --system --add safe.directory '*'

# agent-containers mounts .git/lfs read-only, and `git diff` can re-run the LFS clean filter.
RUN git config --system lfs.storage /tmp/lfs

COPY docker/dev/entrypoint.sh /usr/local/bin/kolibri-dev-entrypoint
COPY docker/dev/lod-entrypoint.sh /usr/local/bin/kolibri-dev-lod-entrypoint
COPY docker/dev/ready.sh /usr/local/bin/kolibri-dev-ready
COPY docker/dev/serve.sh /usr/local/bin/kolibri-dev-serve
ENTRYPOINT ["kolibri-dev-entrypoint"]
CMD ["kolibri-dev-serve"]
