.PHONY: setup setup-hosted setup-modal bootstrap-model-workers deploy-model-workers smoke-model-workers test test-fast lint typecheck coverage lock serve run-example

setup:
	python3 -m bioagent.cli init
	python3 -m bioagent.cli doctor --hosted --json

setup-hosted:
	uv venv --python 3.12 .venv-hosted --allow-existing
	uv pip sync --python .venv-hosted/bin/python requirements-hosted-models.lock
	uv pip install --python .venv-hosted/bin/python --no-deps -e .

setup-modal:
	uv venv --python 3.12 .venv-modal --allow-existing
	uv pip sync --python .venv-modal/bin/python requirements-modal.lock
	uv pip install --python .venv-modal/bin/python --no-deps -e .
	.venv-modal/bin/python -m bioagent.cli setup-modal --modal-bin .venv-modal/bin/modal

bootstrap-model-workers:
	.venv-modal/bin/python -m services.model_gateway.bootstrap bootstrap --env $(or $(ENV),dev) $(foreach family,$(FAMILIES),--family $(family)) $(foreach gate,$(GATES),--accept-gate $(gate))

deploy-model-workers:
	GODSGATE_DEPLOY_ENV=$(or $(ENV),dev) .venv-modal/bin/modal deploy -m services.model_gateway.control_app
	GODSGATE_DEPLOY_ENV=$(or $(ENV),dev) .venv-modal/bin/modal deploy -m services.model_gateway.worker_build_app
	GODSGATE_DEPLOY_ENV=$(or $(ENV),dev) .venv-modal/bin/modal deploy -m services.model_gateway.modal_app

smoke-model-workers:
	.venv-modal/bin/python -m services.model_gateway.bootstrap smoke --env $(or $(ENV),dev) $(foreach family,$(FAMILIES),--family $(family)) $(foreach gate,$(GATES),--accept-gate $(gate))

test:
	python3 -m pytest tests

test-fast:
	python3 -m pytest tests -m "not integration"

lint:
	python3 -m ruff check bioagent tests scripts

typecheck:
	python3 -m mypy

coverage:
	python3 -m pytest tests -m "not integration" --cov=bioagent --cov-branch --cov-report=term-missing

lock:
	uv pip compile pyproject.toml --python-version 3.11 -o requirements.lock
	uv pip compile pyproject.toml --python-version 3.11 --extra dev -o requirements-dev.lock
	uv pip compile pyproject.toml --python-version 3.12 --extra hosted-models -o requirements-hosted-models.lock
	uv pip compile pyproject.toml --python-version 3.12 --extra gateway -o requirements-modal.lock

serve:
	@godsgate_python=python3; \
	if [ -x .venv-hosted/bin/python ]; then godsgate_python=.venv-hosted/bin/python; fi; \
	$$godsgate_python -m bioagent.cli serve --config configs/system.toml --workflow configs/hermes_research_paper_workflow.yaml

run-example:
	python3 -m bioagent.cli research-paper "Tomato root RNA-seq differential expression" --agent hermes --config configs/system.toml --workflow configs/hermes_research_paper_workflow.yaml
