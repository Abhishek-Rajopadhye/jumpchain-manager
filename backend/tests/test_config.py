"""Settings parsing — regression test for comma-separated CORS_ORIGINS in .env."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.core.config import Settings


def test_cors_comma_separated(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:3000")
    assert Settings().cors_origins_list == ["http://localhost:5173", "http://localhost:3000"]


def test_cors_json_list(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", '["http://a.test", "http://b.test"]')
    assert Settings().cors_origins_list == ["http://a.test", "http://b.test"]


def test_cors_single_and_spaces(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", " http://a.test , ")
    assert Settings().cors_origins_list == ["http://a.test"]


def test_cors_default():
    assert "http://localhost:5173" in Settings().cors_origins_list
