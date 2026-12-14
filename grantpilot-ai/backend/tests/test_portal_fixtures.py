"""Deeper portal HTML fixtures — AfDB + Grants.gov shapes."""
from pathlib import Path

from app.discovery.adapters.portals import parse_afdb, parse_by_host, parse_grants_gov

FIXTURES = Path(__file__).resolve().parents[1] / "app" / "discovery" / "fixtures"


def test_grants_gov_fixture_extracts_opp_cards():
    html = (FIXTURES / "portal_grants_gov.html").read_text(encoding="utf-8")
    items = parse_grants_gov(html, "https://www.grants.gov/search")
    titles = [i.title for i in items if not i.insufficient_source]
    assert any("Climate Resilience" in t for t in titles)
    assert any("Sustainable Agriculture" in t for t in titles)
    assert all(i.funder for i in items if "Climate" in i.title)


def test_afdb_fixture_extracts_articles():
    html = (FIXTURES / "portal_afdb.html").read_text(encoding="utf-8")
    items = parse_afdb(html, "https://www.afdb.org/en")
    titles = [i.title.lower() for i in items if not i.insufficient_source]
    assert any("green climate" in t for t in titles)
    assert any("agricultural" in t or "value chain" in t for t in titles)
    assert all(i.funder == "African Development Bank" for i in items if not i.insufficient_source)


def test_parse_by_host_uses_fixture_shapes():
    gov = (FIXTURES / "portal_grants_gov.html").read_text(encoding="utf-8")
    items = parse_by_host(gov, "https://www.grants.gov/search")
    assert len([i for i in items if not i.insufficient_source]) >= 2
