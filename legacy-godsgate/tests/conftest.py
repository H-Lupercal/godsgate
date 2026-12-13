from __future__ import annotations

import pytest


INTEGRATION_TEST_FILES = {
    "test_research_workflow_executor.py",
    "test_workbench_regression.py",
}


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    integration = pytest.mark.integration
    for item in items:
        filename = item.path.name
        if filename.startswith("test_integration_") or filename in INTEGRATION_TEST_FILES:
            item.add_marker(integration)
