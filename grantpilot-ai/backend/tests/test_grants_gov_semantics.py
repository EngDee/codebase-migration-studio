"""Grants.gov Search2 semantics — posted only; never invent KE eligibility."""
from app.discovery.adapters.portals import parse_grants_gov_search2_json


def _hit(**kwargs):
    base = {
        "id": "1",
        "number": "TEST-001",
        "title": "Test Federal Opportunity",
        "agencyName": "Test Agency",
        "oppStatus": "posted",
        "openDate": "01/01/2026",
        "closeDate": "12/31/2026",
    }
    base.update(kwargs)
    return base


def test_posted_is_open_call():
    items = parse_grants_gov_search2_json({"data": {"oppHits": [_hit(oppStatus="posted")]}})
    assert len(items) == 1
    assert items[0].record_type == "open_call"
    assert items[0].countries == "US"
    assert items[0].application_url and "grants.gov" in items[0].application_url


def test_forecasted_not_open_call():
    items = parse_grants_gov_search2_json({"data": {"oppHits": [_hit(oppStatus="forecasted")]}})
    assert items[0].record_type != "open_call"


def test_closed_not_open_call():
    items = parse_grants_gov_search2_json({"data": {"oppHits": [_hit(oppStatus="closed")]}})
    assert items[0].record_type != "open_call"


def test_unknown_status_not_open_call():
    items = parse_grants_gov_search2_json({"data": {"oppHits": [_hit(oppStatus="")]}})
    assert items[0].record_type != "open_call"
    items2 = parse_grants_gov_search2_json({"data": {"oppHits": [_hit(oppStatus="weird")]}})
    assert items2[0].record_type != "open_call"


def test_missing_deadline_still_extracts_with_evidence():
    items = parse_grants_gov_search2_json(
        {"data": {"oppHits": [_hit(closeDate="", openDate="01/01/2026")]}}
    )
    assert items[0].deadline is None
    assert any("oppStatus" in e or "posted" in e for e in items[0].evidence_quotes)


def test_never_implies_kenyan_eligibility():
    items = parse_grants_gov_search2_json({"data": {"oppHits": [_hit()]}})
    assert items[0].countries == "US"
    assert "Kenya" not in (items[0].eligibility_text or "")
    assert "international" in (items[0].eligibility_text or "").lower() or "US" in (
        items[0].eligibility_text or ""
    )
