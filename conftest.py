import pytest


@pytest.fixture(scope="session", autouse=True)
def pgdata(tmp_path_factory):
    from faultline import storage

    storage._DATA_DIR = tmp_path_factory.mktemp("pg")
    yield
    if storage._server is not None:
        storage._server.cleanup()
