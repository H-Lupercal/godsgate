.PHONY: setup test serve run-example

setup:
	python3 -m bioagent.cli init
	python3 -m bioagent.cli doctor

test:
	python3 -m pytest tests

serve:
	python3 -m bioagent.cli serve --config configs/system.toml --workflow configs/hermes_research_paper_workflow.yaml

run-example:
	python3 -m bioagent.cli research-paper "Tomato root RNA-seq differential expression" --agent hermes --config configs/system.toml --workflow configs/hermes_research_paper_workflow.yaml
