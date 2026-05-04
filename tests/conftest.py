from unittest.mock import Mock

import boto3
import pytest


@pytest.fixture(autouse=True)
def mock_boto3_client(monkeypatch):
    """Mock boto3 client to prevent actual AWS calls during testing"""
    mock_client = Mock()

    def mock_boto3_client(*args, **kwargs):
        return mock_client

    monkeypatch.setattr(boto3, "client", mock_boto3_client)
    return mock_client
