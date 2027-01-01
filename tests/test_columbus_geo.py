import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import columbus_geo as g  # noqa: E402


class Folding(unittest.TestCase):
    def test_curly_quotes_fold_to_ascii(self):
        self.assertEqual(g.fold("Hon\u2019s BBQ"), g.fold("Hon's BBQ"))
        self.assertEqual(g.fold("\u201cMama\u201d Cafe"), g.fold('"Mama" Cafe'))
        self.assertEqual(g.fold("Joe\u2018s"), "joes")

    def test_leading_the_and_punctuation(self):
        self.assertEqual(g.fold("The Pearl"), g.fold("Pearl"))
        self.assertEqual(g.fold("Café Brioso"), "cafebrioso")
        self.assertEqual(g.name_relation("Rock & Roll", "Rock and Roll"), "equal")


class SubstringGuard(unittest.TestCase):
    def test_equal_names_match(self):
        self.assertTrue(g.name_match_ok("Bravo", "bravo", False))

    def test_substring_needs_same_line(self):
        self.assertFalse(g.name_match_ok("Bravo", "Bravo Pizza Of Newark", False))
        self.assertTrue(g.name_match_ok("Bravo", "Bravo Pizza Of Newark", True))

    def test_short_names_never_substring(self):
        self.assertEqual(g.name_relation("Bar", "Barley's Brewing"), "")
        self.assertFalse(g.name_match_ok("Bar", "Barley's Brewing", True))

    def test_master_match_substring_without_line_is_ambiguous_not_merged(self):
        rows = [{"name": "Bravo Pizza Of Newark", "email": "", "other_emails": "", "website": "", "phone": "",
                 "address": "", "city": "Newark", "lat": "40.0581", "lon": "-82.4013"}]
        m = g.Master(rows)
        e = {"name": "Bravo", "city": "Newark", "lat": 40.0582, "lon": -82.4013, "phone": "", "address": "",
             "website": "", "emails": []}
        self.assertEqual(m.match(e)[0], "ambiguous")
        e2 = dict(e, name="Bravo Pizza of Newark")
        self.assertEqual(m.match(e2)[0], "match")

    def test_far_equal_name_in_other_town_is_new(self):
        rows = [{"name": "Whit's Frozen Custard", "email": "", "other_emails": "", "website": "", "phone": "",
                 "address": "", "city": "Hilliard", "lat": "40.0334", "lon": "-83.1582"}]
        e = {"name": "Whit\u2019s Frozen Custard", "city": "Delaware", "lat": 40.2987, "lon": -83.068, "phone": "",
             "address": "", "website": "", "emails": []}
        self.assertEqual(g.Master(rows).match(e)[0], None)

    def test_same_phone_and_route_written_two_ways_matches_across_buckets(self):
        # Agape (Plain City row, no map point) and OSM's "Agap\u00e9 Mediterranean" in Rest of Union County: one venue
        rows = [{"name": "Agape", "email": "", "other_emails": "", "website": "", "phone": "(614) 602-1871",
                 "address": "7340 State Route 161 W, Plain City, OH 43064", "city": "Plain City", "lat": "",
                 "lon": ""}]
        e = {"name": "Agap\u00e9 Mediterranean", "city": "Rest of Union County", "lat": 40.08, "lon": -83.21,
             "phone": "(614) 602-1871", "address": "7340 OH-161", "website": "", "emails": []}
        self.assertEqual(g.Master(rows).match(e)[0], "match")
        self.assertNotEqual(g.Master(rows).match(dict(e, address="7340 OH-33"))[0], "match")

    def test_shared_site_and_phone_with_other_house_number_is_not_merged(self):
        # a health-inspection row for the Lewis Center cafe carried the Dublin store's order page and phone
        rows = [{"name": "Qamaria Yemeni Coffee", "email": "", "other_emails": "",
                 "website": "https://order.qamariacoffee.com/order/dublin-oh", "phone": "(380) 218-4524",
                 "address": "8911 S OLD STATE RD, Lewis Center, OH 43035", "city": "Lewis Center", "lat": "",
                 "lon": ""}]
        e = {"name": "Qamaria Yemeni Coffee Co", "city": "Columbus", "lat": 40.0934, "lon": -83.0923,
             "phone": "+1-380-218-4524", "address": "6181 Sawmill Road, Columbus",
             "website": "https://order.qamariacoffee.com/order/dublin-oh", "emails": []}
        self.assertNotEqual(g.Master(rows).match(e)[0], "match")
        self.assertEqual(g.Master(rows).match(dict(e, address="8911 South Old State Road"))[0], "match")

    def test_same_street_same_town_row_without_map_point_matches(self):
        rows = [{"name": "City Barbeque (Gahanna)", "email": "", "other_emails": "", "website": "",
                 "phone": "(614) 583-0999", "address": "108 S Stygler Rd, Gahanna, OH 43230", "city": "Gahanna",
                 "lat": "", "lon": ""}]
        e = {"name": "City Barbeque", "city": "Gahanna", "lat": 40.0178, "lon": -82.8902, "phone": "(614) 416-8890",
             "address": "108 S Stygler Rd, Gahanna", "website": "https://www.citybbq.com/location/Gahanna",
             "emails": []}
        self.assertEqual(g.Master(rows).match(e)[0], "match")
        self.assertIsNone(g.Master(rows).match(dict(e, city="Columbus"))[0])

    def test_fill_keeps_map_point_in_the_rows_town(self):
        class MX:
            def ok(self, *_):
                return True
        st = {k: 0 for k in ("email", "website", "phone", "instagram", "facebook")}
        r = {"name": "Olivia's Kitchens", "email": "x@oliviaskitchens.com", "website": "https://www.oliviaskitchens.com/",
             "phone": "1", "instagram": "i", "facebook": "f", "city": "Galena", "address": "galena, OH", "lat": "",
             "lon": "", "source": "s", "form_status": "", "contact_form_url": ""}
        c = {"name": "Olivia's Kitchens", "city": "Columbus", "address": "800 North High Street", "lat": 39.97,
             "lon": -83.0, "website": "", "emails": [], "phone": "", "srcs": ["osm"], "recs": []}
        g.fill(r, c, MX(), st)
        self.assertEqual(r["lat"], "")
        g.fill(r, dict(c, city="Galena"), MX(), st)
        self.assertEqual(r["lat"], 39.97)


class Ledger(unittest.TestCase):
    def test_unsearched_first_then_oldest(self):
        cells = [{"cell": "b", "osm": "overpass@2026-12-20"}, {"cell": "c", "osm": ""},
                 {"cell": "a", "osm": "overpass@2026-12-01"}, {"cell": "d"}]
        self.assertEqual([c["cell"] for c in g.ledger_order(cells, "osm")], ["c", "d", "a", "b"])

    def test_dense_cell_refined_to_res8(self):
        import h3
        c7 = h3.latlng_to_cell(39.9612, -82.9988, 7)
        led = {c7: {"cell": c7, "res": "7", "parent": "", "bucket": "Columbus", "places": "0"}}
        g.refine(led, {c7: g.DENSE + 1})
        kids = [r for r in led.values() if r["res"] == "8"]
        self.assertEqual(len(kids), 7)
        self.assertTrue(all(r["parent"] == c7 for r in kids))
        self.assertIn(g.work_cell(led, 39.9612, -82.9988), {r["cell"] for r in kids})

    def test_sparse_cell_stays_res7(self):
        import h3
        c7 = h3.latlng_to_cell(40.5, -83.0, 7)
        led = {c7: {"cell": c7, "res": "7", "parent": "", "bucket": "x", "places": "0"}}
        g.refine(led, {c7: 3})
        self.assertEqual(len(led), 1)
        self.assertEqual(g.work_cell(led, 40.5, -83.0), c7)


class ClosedAndDates(unittest.TestCase):
    def test_overture_status(self):
        self.assertTrue(g.is_open_overture("open"))
        self.assertTrue(g.is_open_overture(None))
        self.assertFalse(g.is_open_overture("permanently_closed"))
        self.assertFalse(g.is_open_overture("temporarily_closed"))

    def test_fsq_filter(self):
        today = datetime.date(2026, 12, 31)
        self.assertTrue(g.fsq_keep({"date_closed": None, "date_refreshed": "2026-06-01"}, today))
        self.assertFalse(g.fsq_keep({"date_closed": "2026-01-01", "date_refreshed": "2026-06-01"}, today))
        self.assertFalse(g.fsq_keep({"date_closed": None, "date_refreshed": "2025-11-01"}, today))
        self.assertFalse(g.fsq_keep({"date_closed": None, "date_refreshed": None}, today))

    def test_osm_lifecycle_and_food_tags(self):
        self.assertTrue(g.osm_food({"amenity": "restaurant"}))
        self.assertTrue(g.osm_food({"craft": "brewery"}))
        self.assertFalse(g.osm_food({"amenity": "bank"}))
        self.assertFalse(g.osm_food({"amenity": "cafe", "disused:amenity": "cafe"}))
        self.assertFalse(g.osm_food({"amenity": "cafe", "end_date": "2024"}))

    def test_atp_food_skips_chain_liquor(self):
        self.assertTrue(g.atp_food({"amenity": "fast_food"}))
        self.assertFalse(g.atp_food({"shop": "wine"}))
        self.assertFalse(g.atp_food({"shop": "supermarket"}))


class RingFilter(unittest.TestCase):
    def test_box(self):
        box = (39.0, -84.0, 41.0, -81.5)
        self.assertTrue(g.in_box(39.96, -82.99, box))
        self.assertFalse(g.in_box(41.5, -81.7, box))  # Cleveland
        self.assertFalse(g.in_box(None, -82.9, box))

    @unittest.skipUnless(os.path.exists(os.path.expanduser("~/.foodcontacts-cache/columbus/boundaries.json")),
                         "needs the cached ring boundaries")
    def test_buckets_inside_and_outside(self):
        got = g.buckets([("cbus", 39.9612, -82.9988), ("cle", 41.4993, -81.6944), ("cin", 39.1031, -84.512)])
        self.assertEqual(got.get("cbus"), "Columbus")
        self.assertNotIn("cle", got)
        self.assertNotIn("cin", got)


if __name__ == "__main__":
    unittest.main()
