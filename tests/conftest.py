import pytest

from trialmatch import synth
from trialmatch.retrieve import Index, load_trials


@pytest.fixture(scope="session")
def index():
    return Index(load_trials())


@pytest.fixture(scope="session")
def cohort():
    return synth.patients()
