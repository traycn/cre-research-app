from pipeline.stamp import stamp_html


def test_stamps_local_assets_only():
    html = ('<link rel="stylesheet" href="style.css"><link href="https://cdn.x/leaflet.css" rel="stylesheet">'
            '<script src="grid-engine.js"></script><script src="https://cdnjs.cloudflare.com/x.js"></script>'
            '<a href="grid.html">grid</a>')
    out = stamp_html(html, "abc1234")
    assert 'href="style.css?v=abc1234"' in out and 'src="grid-engine.js?v=abc1234"' in out
    assert 'https://cdn.x/leaflet.css"' in out and 'https://cdnjs.cloudflare.com/x.js"' in out
    assert 'href="grid.html"' in out


def test_restamping_replaces_old_version():
    assert stamp_html('<script src="app.js?v=old"></script>', "new") == '<script src="app.js?v=new"></script>'
