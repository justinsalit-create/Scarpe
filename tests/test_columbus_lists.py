import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import columbus_lists as cl  # noqa: E402


class SamePlace(unittest.TestCase):
    def test_chain_branch_in_other_town_is_not_matched(self):
        e = {"city": "Hilliard", "address": "4138 Main St", "phone": "614-710-1315"}
        r = {"city": "Delaware", "address": "1 S Sandusky St", "phone": "(740) 555-0100"}
        self.assertFalse(cl.same_place(e, r))

    def test_same_town_or_same_street_or_phone_matches(self):
        e = {"city": "Hilliard", "address": "4138 Main St", "phone": "614-710-1315"}
        self.assertTrue(cl.same_place(e, {"city": "Hilliard", "address": "", "phone": ""}))
        self.assertTrue(cl.same_place(e, {"city": "Columbus", "address": "4138 Main Street", "phone": ""}))
        self.assertTrue(cl.same_place(e, {"city": "Columbus", "address": "9 Elm St", "phone": "6147101315"}))

    def test_too_little_to_tell_keeps_domain_match(self):
        e = {"city": "Grandview Heights", "address": "", "phone": ""}
        self.assertTrue(cl.same_place(e, {"city": "Columbus", "address": "945 King Ave", "phone": "614-555-0101"}))


def _knox_page(**rec):
    import html
    import json
    d = {"sections": ["eat-drink"], "categories": ["restaurants-cafes"], "status": "published",
         "title": "The Village Inn", "phone_number": "(740) 427-2112",
         "address_main": {"address_line_1": "102 Gaskin Avenue", "city": "Gambier", "latitude": "40.37",
                          "longitude": "-82.39"},
         "import_url_main": "https://www.villageinngambier.com/?utm=x",
         "import_url_facebook": "https://www.facebook.com/TheVillageInnGambier/", "import_url_instagram": None,
         "external_links": []}
    d.update(rec)
    return '<knox-map :location="' + html.escape(json.dumps(d), quote=True) + '"></knox-map>'


class KnoxPlace(unittest.TestCase):
    def test_eat_drink_place_is_read(self):
        e = cl.knox_place(_knox_page(), "u")
        self.assertEqual(e["name"], "The Village Inn")
        self.assertEqual(e["city"], "Gambier")
        self.assertEqual(e["website"], "https://www.villageinngambier.com/")
        self.assertIn("TheVillageInnGambier", e["facebook"])
        self.assertEqual(e["phone"], "(740) 427-2112")

    def test_not_food_or_outside_knox_is_dropped(self):
        self.assertIsNone(cl.knox_place(_knox_page(sections=["stay"]), "u"))
        self.assertIsNone(cl.knox_place(_knox_page(address_main={"city": "Loudonville"}), "u"))
        self.assertIsNone(cl.knox_place("<html></html>", "u"))

    def test_small_village_filed_under_rest_of_county(self):
        e = cl.knox_place(_knox_page(address_main={"city": "Danville"}), "u")
        self.assertEqual(e["city"], "Rest of Knox County")

    def test_bureau_and_platform_links_not_taken(self):
        e = cl.knox_place(_knox_page(import_url_main="https://www.toasttab.com/x",
                                     import_url_instagram="https://www.instagram.com/visitknoxohio"), "u")
        self.assertEqual(e["website"], "")
        self.assertEqual(e["instagram"], "")


class KnoxClean(unittest.TestCase):
    def _e(self, name, website, facebook=""):
        return {"name": name, "website": website, "facebook": facebook, "category": "Restaurant"}

    def test_wrong_shared_and_chain_sites_cleared(self):
        out = cl.knox_clean([self._e("Centerbean Coffee", "https://www.tablerockgc.com"),
                             self._e("Cindy's Pierogis", "http://www.eatadc.com/"),
                             self._e("Georgetown BBQ", "http://www.eatadc.com/"),
                             self._e("Papa John's Pizza", "https://www.papajohns.com/",
                                     "https://www.facebook.com/papajohns"),
                             self._e("Happy Bean", "http://happybeancoffeeshop.com/")])
        self.assertEqual([e["website"] for e in out], ["", "", "", "", "http://happybeancoffeeshop.com/"])
        self.assertEqual(out[3]["facebook"], "")

    def test_branch_pages_of_one_chain_kept_and_non_food_dropped(self):
        out = cl.knox_clean([self._e("Whit's Frozen Custard of Danville", "https://whitscustard.com/locations/danville"),
                             self._e("Whit's Frozen Custard of Mount Vernon",
                                     "https://whitscustard.com/locations/mount-vernon"),
                             self._e("FitMix Nutrition Studio", "")])
        self.assertEqual(len(out), 2)
        self.assertTrue(all(e["website"] for e in out))
        self.assertEqual(out[0]["category"], "Ice cream")


class MergeGuards(unittest.TestCase):
    def test_names_overlap(self):
        self.assertTrue(cl.names_overlap("The Pub", "The Bad Apple Pub"))
        self.assertFalse(cl.names_overlap("Cindy's Pierogis", "Georgetown BBQ"))

    def test_far_in_bucket(self):
        r = {"lat": "40.4405", "lon": "-82.2594"}
        self.assertTrue(cl.far_in_bucket({"city": "Rest of Knox County", "lat": 40.4097, "lon": -82.3554}, r))
        self.assertFalse(cl.far_in_bucket({"city": "Rest of Knox County", "lat": 40.4405, "lon": -82.2595}, r))
        self.assertFalse(cl.far_in_bucket({"city": "Gambier", "lat": 40.0, "lon": -82.0}, r))
        self.assertFalse(cl.far_in_bucket({"city": "Rest of Knox County"}, r))


if __name__ == "__main__":
    unittest.main()
