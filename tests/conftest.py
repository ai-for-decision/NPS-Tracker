"""Shared test settings: files the post-card features write (card edits, brand kit, chosen style) go to a temporary
folder in every test, never into the repository's content/ folder."""

import pytest

from nps import config, db as dbmod
from nps.content import brand, edits, posts
from nps.users import store as user_store


@pytest.fixture(autouse=True)
def _content_files_in_tmp(tmp_path, monkeypatch):
    monkeypatch.setattr(edits, "EDITS_DIR", tmp_path / "content-edits")
    monkeypatch.setattr(brand, "BRAND_FILE", tmp_path / "brand.yaml")
    monkeypatch.setattr(brand, "LOGO_FILE", tmp_path / "brand" / "logo.png")
    monkeypatch.setattr(posts, "STYLE_FILE", tmp_path / "post_style.yaml")


@pytest.fixture(autouse=True)
def _users_db_in_tmp(tmp_path, monkeypatch):
    """Accounts and saved work go to a throwaway users database in every test, never data/users.db."""
    monkeypatch.setattr(config, "USER_DATABASE_URL", f"sqlite:///{tmp_path / 'users-test.db'}")
    dbmod._get_user_db.cache_clear()
    user_store.clear_session_cache()
    yield
    dbmod._get_user_db.cache_clear()
    user_store.clear_session_cache()
