"""Preferences upsert: a save for a user with no row must create it,
not silently no-op behind {"ok": true}."""

import pytest

from app.services import user_preferences as up


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setattr(up, '_db_path', tmp_path / 'prefs.db')
    monkeypatch.setattr(up, '_engine', None)
    monkeypatch.setattr(up, '_SessionLocal', None)
    return up.user_preferences_service


def test_set_language_creates_missing_row(service):
    # No page render happened: the row does not exist yet.
    user_id = 4242
    service.set_language(user_id, 'en')
    prefs = service.get_preferences(user_id)
    assert prefs['ui_language'] == 'en'
    # Defaults survive for the untouched columns.
    assert prefs['theme'] == 'light'
    assert prefs['voice_language'] == 'es'


def test_set_theme_creates_missing_row(service):
    user_id = 4243
    service.set_theme(user_id, 'dark')
    assert service.get_preferences(user_id)['theme'] == 'dark'


def test_set_all_preferences_creates_missing_row(service):
    user_id = 4244
    service.set_all_preferences(user_id, theme='system', voice_language='en')
    prefs = service.get_preferences(user_id)
    assert prefs['theme'] == 'system'
    assert prefs['voice_language'] == 'en'
    assert prefs['ui_language'] == 'es'


def test_updates_existing_row(service):
    user_id = 4245
    service.set_language(user_id, 'en')
    service.set_language(user_id, 'es')
    assert service.get_preferences(user_id)['ui_language'] == 'es'
