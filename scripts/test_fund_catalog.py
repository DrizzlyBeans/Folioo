import datetime as dt
import unittest
from update_fund_catalog import valid_isin, validated, parse_vanguard, VANGUARD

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
if __name__=="__main__":unittest.main()
