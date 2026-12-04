import datetime as dt
import unittest
from update_fund_catalog import valid_isin, validated, parse_vanguard, VANGUARD, parse_fidelity, FIDELITY

class NavTest(unittest.TestCase):
    def setUp(self):
        self.today=dt.date(2026,12,4)
        self.isin,self.name,self.identity,self.url=VANGUARD[0]
        self.quote={"name":self.name,"date":"2026-12-03","currency":"GBP","nav":200.0}
    def test_identifiers(self):
        for isin,*_ in VANGUARD:self.assertTrue(valid_isin(isin))
        self.assertFalse(valid_isin("GB00B59G4Q74"))
    def test_reject_bad_data(self):
        for patch in [{"date":"2026-11-01"},{"date":"2026-12-05"},{"currency":"GBX"},{"nav":-1},{"nav":True},{"nav":float("inf")}]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                validated(self.isin,{**self.quote,**patch},self.today)
    def test_vanguard(self):
        page=f"<h1>{self.identity}</h1><h2>Historical Prices</h2><table><tr><th>Date</th><th>NAV (GBP)</th></tr><tr><td>03 Dec 2026</td><td>£1,234.5678</td></tr><tr><td>02 Dec 2026</td><td>£1,200.0000</td></tr></table><p>ISIN:{self.isin}</p>"
        result=parse_vanguard(page,self.isin,self.name,self.identity,self.url,self.today)
        self.assertEqual(result["nav"],1234.5678)
        with self.assertRaises(ValueError):parse_vanguard(page.replace(self.isin,"GB00B59G4Q74"),self.isin,self.name,self.identity,self.url,self.today)
    def test_fidelity_prices(self):
        for isin,name,identity,url in FIDELITY:
            with self.subTest(isin=isin):
                self.assertTrue(valid_isin(isin))
                page=f"<h1>{identity}</h1><div>Last buy/sell price</div><h3>248.10p</h3><div>ISIN</div><h3>{isin}</h3><p>Prices updated as at 03 Dec 2026</p><p>Prices in GBX</p>"
                q=parse_fidelity(page,isin,name,identity,url,self.today)
                self.assertAlmostEqual(q["nav"],2.481)
                for bad in (page.replace("03 Dec 2026","03 Nov 2026"),page.replace("GBX","GBP"),page.replace(isin,"GB00B0CNH000"),page.replace("248.10p","£248.10")):
                    with self.assertRaises(ValueError):parse_fidelity(bad,isin,name,identity,url,self.today)
if __name__=="__main__":unittest.main()
