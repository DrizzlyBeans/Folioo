import unittest
from update_property_index import parse, REGIONS

def fixture(base=100):
    rows=["Date,RegionName,AreaCode,AveragePrice,Index"]
    for region in sorted(REGIONS):
        for month in range(1,13):
            rows.append(f"01/{month:02}/2023,{region},X,250000,{base+month-1}")
    return ("\n".join(rows)+"\n").encode()

class PropertyIndexTests(unittest.TestCase):
    def test_rebased_current_index(self):
        data=parse(fixture())
        self.assertEqual(set(data),REGIONS)
        self.assertEqual(data["North West"]["2023-01"],100)
        self.assertEqual(data["North West"]["2023-12"],111)
    def test_reject_wrong_base(self):
        with self.assertRaises(ValueError):parse(fixture(50))
    def test_reject_truncated_series(self):
        with self.assertRaises(ValueError):parse(b"Date,RegionName,AreaCode,AveragePrice,Index\n01/01/2023,United Kingdom,X,250000,100\n")
if __name__=="__main__":unittest.main()
