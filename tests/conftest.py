"""Wspolne elementy testow: syntetyczny projekt z wzorcami i nauczone z niego szablony."""
from __future__ import annotations

import pytest

from mxgen import selfcheck, templates
from mxgen.mprio import Project
from tests import synthetic


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Dane lokalne (szablony, kopie robocze) trafiaja do katalogu tymczasowego, nie do repo."""
    monkeypatch.setenv("MXGEN_HOME", str(tmp_path / "local"))
    monkeypatch.setenv("MXGEN_SKIP_PROCESS_CHECK", "1")


@pytest.fixture
def project(tmp_path):
    return synthetic.build_project(tmp_path / "proj", name="App.mpr")


@pytest.fixture
def learned(project):
    proj = Project(project["mpr"])
    t = templates.learn(proj, synthetic.M)
    selfcheck.run(proj, t)
    return t
