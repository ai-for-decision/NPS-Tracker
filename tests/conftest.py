"""Shared test settings: files the post-card features write (card edits, brand kit, chosen style) go to a temporary
folder in every test, never into the repository's content/ folder."""

import pytest

from nps.content import brand, edits, posts


@pytest.fixture(autouse=True)
def _content_files_in_tmp(tmp_path, monkeypatch):
    monkeypatch.setattr(edits, "EDITS_DIR", tmp_path / "content-edits")
    monkeypatch.setattr(brand, "BRAND_FILE", tmp_path / "brand.yaml")
    monkeypatch.setattr(brand, "LOGO_FILE", tmp_path / "brand" / "logo.png")
    monkeypatch.setattr(posts, "STYLE_FILE", tmp_path / "post_style.yaml")
