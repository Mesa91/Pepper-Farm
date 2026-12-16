"""Configurazione dei test: Home Assistant senza frontend reale."""
from __future__ import annotations

from unittest.mock import patch

import pytest

import custom_components.pepper_farm as pepper

pytest_plugins = "pytest_homeassistant_custom_component"


@pytest.fixture
def no_frontend(hass, enable_custom_integrations):
    """Abilita l'integrazione; pannello e file statici non servono ai test: li simulo."""
    hass.config.components.update({"frontend", "panel_custom"})
    with (
        patch.object(pepper, "_register_static"),
        patch.object(pepper, "_register_panel"),
        patch.object(pepper, "_remove_panel"),
    ):
        yield
