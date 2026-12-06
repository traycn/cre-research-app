"""Offline tests for the Census Geocoder adapter."""
import datetime as dt

from pipeline.sources import geocode as g


def test_split_city_line():
    assert g.split_city_line("SANTA MARIA, CA 93454") == ("SANTA MARIA", "CA", "93454")
    assert g.split_city_line("LOMPOC, CA 93436-1234") == ("LOMPOC", "CA", "93436")
    assert g.split_city_line("Goleta") == ("Goleta", "CA", "")


def test_parse_batch_response():
    text = ('"0","224 F ST, LOMPOC, CA, 93436","Match","Exact","224 F ST, LOMPOC, CA, 93436","-120.455263569278,34.641036537134","108599013","L"\n'
            '"1","1 NOWHERE, X, CA, 00000","No_Match"\n"2","2 TIE ST, X, CA, 00000","Tie"\n')
    r = g.parse_batch_response(text)
    assert r["0"] == {"x": -120.455264, "y": 34.641037, "match": "Exact", "matched_address": "224 F ST, LOMPOC, CA, 93436"}
    assert r["1"] == {"match": "No_Match"} and r["2"] == {"match": "Tie"}


class Sess:
    def __init__(self):
        self.posts = []

    def post(self, url, data=None, files=None, timeout=None):
        self.posts.append(files["addressFile"][1])
        class R:
            text = '"0","x","Match","Exact","224 F ST, LOMPOC, CA, 93436","-120.45,34.64","1","L"\n"1","y","No_Match"\n'
            def raise_for_status(self): pass
        return R()


def test_geocode_caches_and_retries_old_misses(tmp_path, monkeypatch):
    monkeypatch.setattr(g, "CACHE", tmp_path / "geo.json")
    s = Sess()
    addrs = [("224 F ST", "LOMPOC", "CA", "93436"), ("1 NOWHERE", "LOMPOC", "CA", "93436")]
    r = g.geocode(s, addrs, today=dt.date(2026, 12, 6))
    assert r[g.key(*addrs[0])]["x"] == -120.45 and r[g.key(*addrs[1])]["match"] == "No_Match"
    assert len(s.posts) == 1
    g.geocode(s, addrs, today=dt.date(2027, 1, 1))     # cached; miss not yet stale
    assert len(s.posts) == 1
    g.geocode(s, addrs, today=dt.date(2027, 4, 1))     # miss older than 90 days: retried alone
    assert len(s.posts) == 2 and "1 NOWHERE" in s.posts[1] and "224 F ST" not in s.posts[1]
