"""Direct Mode fixtures for Retro: every test gets `world` (see tools/directworld.py)."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from tools.directworld import World  # noqa: E402


@pytest.fixture
def world(direct_vm):
    return World(direct_vm)
