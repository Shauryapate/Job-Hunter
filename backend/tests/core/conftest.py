"""Fixtures for the core tests."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.api.app_client import app_client


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    """Test client with an allowed Host and the app header (section 12.5)."""
    return app_client(app)
