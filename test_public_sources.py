import datetime as dt
import unittest
from public_sources import refresh, viohy, bigplay, VIOHY

NOW=dt.datetime(2027,1,2,11,0,tzinfo=dt.timezone.utc)
RATES={"TRY":51.87,"USD":1}
def v(id=476,prize="600 ₺",status="KAYITLAR AÇIK",game="pubg",closes="2027-01-02T20:59:00+03:00"):
    return f'''<a data-tournament-card-id="{id}" href="/tournament.php?id={id}">
<div class="cover vc-cover {game} default-cover"><span class="vc-status" data-card-registration-end="{closes}">{status}</span></div>
<span class="vc-meta-pill vc-meta-title" title="N255 Evening">N255 Evening</span>
<div class="vc-finance-prize"><small>Ödül</small><strong>{prize}</strong></div>
<div data-countdown-target="2027-01-02T21:00:00+03:00"></div></a>'''
def b(slug="bigdraft-222-pubg-mobile",price="100$",state="is-active",name="BigDraft #222: PUBG Mobile"):
    return f'''<a href="/en/esports-mobile-tournaments/{slug}"><span class="{state}">ACTIVE</span>
<p class="tc-mobile__title">{name}</p><p class="tc-mobile__meta">4 January, 18:00 МСК</p>
<p class="tc-mobile__prize">{price}</p></a>'''
class PublicSources(unittest.TestCase):
    def test_viohy(self):
        page="PUBG Mobile"+v()+v(477,"500 ₺")+v(478,status="TAMAMLANDI")+v(479,game="other")+v(480,closes="2027-01-01T20:59:00+03:00")
        rows=viohy(page,NOW,RATES)
        self.assertEqual([e["id"] for e in rows],["viohy-476"])
        self.assertEqual(rows[0]["at"],int(dt.datetime(2027,1,2,18,tzinfo=dt.timezone.utc).timestamp()*1000))
        self.assertIn("11:30 PM IST",rows[0]["about"])
        self.assertIsNone(rows[0]["fee"])
    def test_bigplay(self):
        rows=bigplay(b()+b(slug="duo-pubg-mobile",price="1950 UC")+b(slug="finished-pubg-mobile",state="finished")+b(slug="other-mlbb",name="MLBB"),NOW,RATES)
        self.assertEqual([e["id"] for e in rows],["bigplay-bigdraft-222-pubg-mobile"])
        self.assertEqual(rows[0]["end"],"")
        self.assertIn("08:30 PM IST",rows[0]["about"])
    def test_merge_repeats_and_failure(self):
        data={"orgs":[{"id":"viohy"},{"id":"bigplay"}],"events":[{"id":"old","page":"https://example.test","keep":["name"]}],"rates":RATES}
        source=lambda url:"PUBG Mobile"+v() if url==VIOHY else b()
        self.assertEqual(refresh(data,NOW,source),2)
        self.assertEqual(refresh(data,NOW,source),0)
        self.assertEqual(data["events"][0]["id"],"old")
        def failing(url):raise OSError("blocked")
        self.assertEqual(refresh(data,NOW,failing),0)
        self.assertEqual(len(data["events"]),3)
if __name__=="__main__":unittest.main()
