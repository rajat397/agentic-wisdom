"""Shared fixtures for the wisdom slice tests."""

import pytest


@pytest.fixture
def project(tmp_path):
    """An empty project directory; the log lives at <project>/.wisdom/wisdom.db."""
    return tmp_path
