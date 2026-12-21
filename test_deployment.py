"""Keep the local deployment check usable without Docker or a running model."""

from os import environ
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import app
from verify_deployment import verify


class DeploymentTest(TestCase):
    @patch.dict(environ, {"SOC_LOCAL_MODEL": ""})
    def test_offline_replay_and_bilingual_reports(self):
        with TestClient(app) as client:
            verify(client)
