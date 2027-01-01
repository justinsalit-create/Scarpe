import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import uk_directories as d  # noqa: E402

FFS = "Fabulous Farm Shops producers and farm shops"


class FabulousFarmShopsTest(unittest.TestCase):
    def test_registered_as_listing_source(self):
        seeds, prof, cat = d.SOURCES[FFS]
        self.assertIsNone(prof)  # producer and farm shop links are on the listing pages themselves
        self.assertEqual(len(seeds), len(set(seeds)))
        self.assertIn("https://www.fabulousfarmshops.co.uk/uk-producers-directory/", seeds)
        self.assertIn("https://www.fabulousfarmshops.co.uk/devon-producers/", seeds)
        self.assertIn("https://www.fabulousfarmshops.co.uk/north-yorkshire/", seeds)
        self.assertTrue(all(s.startswith("https://www.fabulousfarmshops.co.uk/") for s in seeds))

    def test_adverts_dropped(self):
        page = ('<a href="https://www.britstops.com/host?utm_campaign=x">x</a>'
                '<a href="https://riseandshine.hale-events.com/?referrer=FFSWEB27">x</a>'
                '<a href="https://gff.co.uk/publications/fine-food-digest/">x</a>'
                '<a href="https://thesourcetradeshow.co.uk/">x</a>'
                '<a href="https://www.farmshopanddelishow.co.uk/?utm_source=Online">x</a>'
                '<a href="http://www.yorkshirepasta.co.uk/">Yorkshire Pasta</a>'
                '<a href="https://www.country-harvest.co.uk/">Country Harvest</a>')
        got = d.ext_links(page, "https://www.fabulousfarmshops.co.uk/north-yorkshire/")
        self.assertEqual(got, ["http://www.yorkshirepasta.co.uk/", "https://www.country-harvest.co.uk/"])

    def test_candle_maker_not_food(self):
        self.assertFalse(d.is_food("homecountyco.com",
                                   "Home County Co. | Unique British County-Inspired Home Fragrances"))
        self.assertTrue(d.is_food("flower-farm.co.uk", "Flower Farm | Farm Shop, butchery & delicatessen"))


if __name__ == "__main__":
    unittest.main()
