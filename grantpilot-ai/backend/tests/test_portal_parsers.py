from app.discovery.adapters.portals import parse_afdb, parse_by_host, parse_grants_gov


def test_grants_gov_opp_number():
    html = '''
    <div data-opp-number="EPA-2026-01"><h2>Climate Resilience Grant Program</h2></div>
    '''
    items = parse_grants_gov(html, "https://www.grants.gov/search")
    assert any("Climate Resilience" in i.title for i in items)


def test_afdb_article_links():
    html = '''
    <article><a href="/en/news/green-fund">Green climate fund window for SMEs</a></article>
    '''
    items = parse_afdb(html, "https://www.afdb.org/en")
    assert items
    assert items[0].funder == "African Development Bank"


def test_parse_by_host_dispatch():
    html = '<script type="application/ld+json">{"@type":"WebPage","name":"Funding call for innovators","url":"https://www.worldbank.org/en/x"}</script>'
    items = parse_by_host(html, "https://www.worldbank.org/en")
    assert any("Funding call" in i.title for i in items)
