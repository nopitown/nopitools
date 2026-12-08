import pytest
from fastapi.testclient import TestClient

from nopitools.api import create_app
from nopitools.config import Settings


@pytest.fixture
def settings(tmp_path):
    return Settings(
        _env_file=None,
        gemini_api_key="test",
        text_model="fake-text",
        image_model="fake-image",
        client_secret="s" * 32,
        daily_limit_per_ip=3,
        daily_limit_total=5,
        data_dir=tmp_path,
    )


@pytest.fixture
def client(settings):
    return TestClient(create_app(settings))
