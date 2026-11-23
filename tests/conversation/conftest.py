import pytest
import trackb_fakes as fakes

from setuhaul.config import Settings


@pytest.fixture
def settings() -> Settings:
    return Settings.from_env({})


@pytest.fixture
def ctx_of(working_db):
    def _ctx(shipment_id: str):
        return fakes.shipment_context(working_db, shipment_id)

    return _ctx
