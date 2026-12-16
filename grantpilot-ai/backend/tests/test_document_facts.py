"""Document fact extraction — grounded text only, no invention."""
from app.services.document_facts import extract_facts_from_bytes


def test_extracts_registration_when_labeled():
    text = b"""Company Profile
Registration Number: PVT-ABC123XY
Country: Kenya
Revenue: USD 120,000
"""
    facts = extract_facts_from_bytes(text, content_type="text/plain", filename="profile.txt")
    keys = {f.fact_key for f in facts}
    assert "registration_number" in keys
    reg = next(f for f in facts if f.fact_key == "registration_number")
    assert "PVT-ABC123XY" in reg.fact_value
    assert reg.confidence >= 0.5
    assert reg.excerpt


def test_no_facts_from_empty_or_image_type():
    assert extract_facts_from_bytes(b"", content_type="text/plain") == []
    # Image bytes without OCR config must not invent facts
    assert extract_facts_from_bytes(b"\x89PNG\r\n", content_type="image/png") == []


def test_ignores_placeholder_values():
    text = b"Registration Number: N/A\nPartner: TBD\n"
    facts = extract_facts_from_bytes(text, content_type="text/plain")
    assert facts == []
