REGISTRY  := ghcr.io/ptinkler
IMAGE_APP := $(REGISTRY)/cyno-studio
IMAGE_NGX := $(REGISTRY)/cyno-studio-nginx
TAG       := latest

# Everything but build/push/vpn runs in the dev container (Dockerfile.dev), so the host needs only Docker and make.
# `make lint HOST=1` runs on the host instead (it then needs uv and Node 24); e2e-visual is container-only.
RUN  := scripts/dev-run.sh
UV   := uv run --frozen
NPM  := npm --prefix src/js
BIND := $(if $(HOST),127.0.0.1,0.0.0.0)

.PHONY: dev-image shell lock build push tag dev dev-api dev-frontend lint format test gen-api hooks vpn-restart vpn-status vpn-logs db-migrate db-upgrade db-downgrade db-history

build:
	docker build -t $(IMAGE_APP):$(TAG) .
	docker build -f nginx/Dockerfile -t $(IMAGE_NGX):$(TAG) .

push: build
	docker push $(IMAGE_APP):$(TAG)
	docker push $(IMAGE_NGX):$(TAG)

tag:
	$(eval LATEST := $(shell git tag --sort=-version:refname | head -1 || echo "v0.0.0"))
	$(eval PATCH  := $(shell echo $(LATEST) | awk -F. '{print $$3+1}'))
	$(eval NEXT   := $(shell echo $(LATEST) | awk -F. -v p=$(PATCH) '{print $$1"."$$2"."p}'))
	git tag $(NEXT) && git push origin $(NEXT)

# Rebuild the dev container after changing Dockerfile.dev or the Playwright version; `shell` opens a shell in it
dev-image:
	$(RUN) --build

shell:
	$(RUN) bash

dev-api:
	DEV_SERVICE=api $(RUN) $(UV) uvicorn web.api:app --app-dir src/py --reload --reload-dir src/py --host $(BIND) --port 5000

dev-frontend:
	DEV_SERVICE=web $(RUN) $(NPM) run dev -- --host $(BIND)

dev:
	$(MAKE) -j2 dev-api dev-frontend

# Code standards: ruff + basedpyright (Python) and ESLint + Prettier + vue-tsc (frontend). CI runs `lint`.
lint:
	$(RUN) $(UV) ruff check .
	$(RUN) $(UV) ruff format --check .
	$(RUN) $(UV) basedpyright
	$(RUN) $(NPM) run lint
	$(RUN) $(NPM) run format:check
	$(RUN) $(NPM) run typecheck

format:
	$(RUN) $(UV) ruff check --fix .
	$(RUN) $(UV) ruff format .
	$(RUN) $(NPM) run lint:fix
	$(RUN) $(NPM) run format

# Run the lint checks on every commit (.githooks/pre-commit runs .pre-commit-config.yaml;
# from git for Windows it runs them inside WSL)
hooks:
	git config core.hooksPath .githooks

test:
	$(RUN) $(UV) python -m pytest -q
	$(RUN) $(NPM) test

# End-to-end: build the frontend, then run Playwright against the app + mock providers (tests/mock_providers).
# ARGS passes through, e.g. ARGS="uploads"
e2e:
	$(RUN) $(NPM) run build
	$(RUN) $(NPM) run e2e -- $(ARGS)

# Screenshot comparisons. The container's Chromium renders like CI's (same Playwright image), so they match.
# e2e-visual-update rewrites the baselines (src/js/e2e/visual/__screenshots__): look at the images before committing them.
e2e-visual:
	$(if $(HOST),$(error e2e-visual needs the container: baselines come from its fonts))
	$(RUN) $(NPM) run build
	$(RUN) $(NPM) run e2e:visual -- $(ARGS)

e2e-visual-update:
	$(MAKE) e2e-visual ARGS="--update-snapshots $(ARGS)"

# The mock providers on their own (http://127.0.0.1:5056/docs), e.g. to point a dev server at them
mock-providers:
	DEV_SERVICE=mock $(RUN) env PYTHONPATH=src/py:. $(UV) python -m tests.mock_providers --host $(BIND)

# Regenerate the frontend's API types (src/js/src/api/schema.d.ts) from the backend's OpenAPI schema.
# CI runs this too and fails if the committed file is stale.
gen-api:
	$(RUN) scripts/gen-api.sh

# Pollo model maintenance scripts (src/py is put on the path for you). Pass options with ARGS, e.g.
#   make audit-models ARGS="--key sk-..."
# Re-resolve uv.lock (add --upgrade to move everything forward)
lock:
	$(RUN) uv lock

audit-models:
	$(RUN) env PYTHONPATH=src/py $(UV) python -m scripts.audit_pollo_models $(ARGS)

probe-models:
	$(RUN) env PYTHONPATH=src/py $(UV) python -m scripts.probe_pollo_models $(ARGS)

vpn-restart:
	docker compose --profile vpn restart gluetun

vpn-status:
	docker compose --profile vpn exec gluetun cat /tmp/gluetun/ip
	@echo "---"
	docker compose --profile vpn exec gluetun wget -qO- ifconfig.me 2>/dev/null || echo "(could not reach ifconfig.me)"

vpn-logs:
	docker compose --profile vpn logs gluetun --tail 30

# ── Database migrations (Alembic) ──────────────────
db-migrate:  ## Generate a new migration: make db-migrate msg="add foo column"
	$(RUN) $(UV) alembic revision --autogenerate -m "$(msg)"

db-upgrade:  ## Apply all pending migrations
	$(RUN) $(UV) alembic upgrade head

db-downgrade:  ## Revert the last migration
	$(RUN) $(UV) alembic downgrade -1

db-history:  ## Show migration history
	$(RUN) $(UV) alembic history --verbose
