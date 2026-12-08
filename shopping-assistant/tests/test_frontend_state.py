import os
import sys
from types import ModuleType, SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "frontend"))
streamlit_stub = ModuleType("streamlit")
streamlit_stub.session_state = {}
sys.modules.setdefault("streamlit", streamlit_stub)

import api


class SessionState(dict):
    def __getattr__(self, key):
        try:
            return self[key]
        except KeyError as exc:
            raise AttributeError(key) from exc

    def __setattr__(self, key, value):
        self[key] = value


def test_logout_resets_theme_to_cream(monkeypatch):
    session_state = SessionState({
        "token": "token",
        "username": "shopper",
        "logged_in": True,
        "app_theme": "Dark",
        "saved_theme": "Dark",
        "theme_selector": "Dark",
        "theme_user": "shopper",
        "profile_theme_selector": "Dark",
    })
    monkeypatch.setattr(api, "st", SimpleNamespace(session_state=session_state))

    api.logout()

    assert session_state["logged_in"] is False
    assert session_state["app_theme"] == "Cream"
    assert "saved_theme" not in session_state
    assert "theme_user" not in session_state
