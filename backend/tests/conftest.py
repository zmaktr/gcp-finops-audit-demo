import pytest
from fastapi.testclient import TestClient

from gcp_finops_audit.analysis import run_audit
from gcp_finops_audit.api import create_app
from gcp_finops_audit.generator import generate


@pytest.fixture(scope="session")
def dataset():
    return generate()


@pytest.fixture(scope="session")
def audit(dataset):
    return run_audit(dataset)


@pytest.fixture(scope="session")
def findings(audit):
    return audit["findings"]


@pytest.fixture(scope="session")
def client(audit):
    with TestClient(create_app(audit)) as c:
        yield c
