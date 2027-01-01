import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import uk_namelist as n  # noqa: E402


class CotswoldFayreTest(unittest.TestCase):
    NEW = ('<div class="collection-card"><a\n    href="/collections/baboo-gelato"\n    '
           'class="collection-card__wrapper relative flex">\n<div><img src="//x/Baboo-Gelato-Logo.png" alt="Baboo Gelato"'
           ' srcset="x"></div></a></div>')
    AZ = ('<a href="/collections/aagrah">Aagrah</a><a href="/collections/annas">Anna&#39;s</a>'
          '<a href="/collections/baboo-gelato">Baboo Gelato</a><a href="/collections/adios-plastic">Adios Plastic</a>'
          '<a href="/collections/who-gives-a-crap">Who Gives A Crap</a>'
          '<a href="/collections/dewkes-snacks-for-dogs">Dewkes Snacks for Dogs</a>'
          '<a href="/collections/the-cheeky-panda">The Cheeky Panda</a>')

    def test_names_from_both_pages(self):
        got = n.cotswold_fayre_names([("https://cf/pages/new-brands", self.NEW), ("https://cf/pages/brands", self.AZ)])
        names = [e["name"] for e in got]
        self.assertEqual(names, ["Baboo Gelato", "Aagrah", "Anna's"])
        self.assertEqual(got[0]["src"], "https://cf/pages/new-brands")  # a new brand keeps the New Brands page

    def test_non_food_left_out(self):
        got = {e["name"] for e in n.cotswold_fayre_names([("u", self.AZ)])}
        for bad in ("Adios Plastic", "Who Gives A Crap", "Dewkes Snacks for Dogs", "The Cheeky Panda"):
            self.assertNotIn(bad, got)

    def test_range_venue_guard(self):
        self.assertTrue(n.RANGE_VENUE.search("Café | Café, The Miller's Kitchen, Kersey"))
        self.assertTrue(n.RANGE_VENUE.search("Delicious wood-fired seasonal food and changing menus at Loddon Brewery"))
        self.assertFalse(n.RANGE_VENUE.search("EAGER Extra ordinary, extremely online juice. Drinks delivered direct"))
        self.assertIn("cotswold_fayre", n.RANGE_SOURCES)
        self.assertNotIn("wba", n.RANGE_SOURCES)  # bread award winners are often bakery cafes

    def test_registered(self):
        self.assertIn("cotswold_fayre", n.SOURCES)


class EpicuriumTest(unittest.TestCase):
    XML = ('<urlset><url><loc>https://www.epicurium.co.uk/</loc></url>'
           '<url><loc>https://www.epicurium.co.uk/our-brands/raging-bull-biltong/</loc></url>'
           '<url><loc>https://www.epicurium.co.uk/our-brands/the-savourists-2/</loc></url>'
           '<url><loc>https://www.epicurium.co.uk/our-brands/booja-booja/</loc></url>'
           '<url><loc>https://www.epicurium.co.uk/our-brands/orange-county-cbd/</loc></url>'
           '<url><loc>https://www.epicurium.co.uk/categories/wholesale-crisps-and-snacks/</loc></url></urlset>')

    def test_names(self):
        got = n.epicurium_names(self.XML)
        self.assertEqual([e["name"] for e in got], ["Raging Bull Biltong", "The Savourists"])
        self.assertEqual(got[1]["src"], "https://www.epicurium.co.uk/our-brands/the-savourists-2/")
        self.assertEqual(got[1]["slug"], "ep-the-savourists")

    def test_registered(self):
        self.assertIn("epicurium", n.SOURCES)
        self.assertIn("epicurium", n.RANGE_SOURCES)


if __name__ == "__main__":
    unittest.main()
