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


def _hh_page(**rec):
    import json
    d = {"@context": "https://schema.org", "@type": "Restaurant", "name": "Maya Burrito Co.",
         "url": "http://www.mayaburritoco.com/", "sameAs": ["https://www.facebook.com/mayaburritoco/",
                                                            "https://www.instagram.com/mayaburritoco/"],
         "address": {"addressLocality": "Logan", "streetAddress": "12 E. Main St."}, "email": "mayaburritoco@gmail.com",
         "geo": {"latitude": 39.5403628, "longitude": -82.4083369}, "telephone": "(740) 380-9773"}
    d.update(rec)
    return '<script type="application/ld+json">' + json.dumps(d) + "</script>"


HH_URL = "https://www.explorehockinghills.com/food-drink/restaurants/x/"


class HockingHills(unittest.TestCase):
    def test_place_record_is_read(self):
        e = cl.hh_place(_hh_page(), HH_URL)
        self.assertEqual((e["name"], e["city"], e["email"], e["website"]),
                         ("Maya Burrito Co.", "Logan", "mayaburritoco@gmail.com", "http://www.mayaburritoco.com/"))
        self.assertIn("instagram.com/mayaburritoco", e["instagram"])
        self.assertEqual(e["category"], "Restaurant")

    def test_outside_ring_clubs_and_category_pages_dropped(self):
        self.assertIsNone(cl.hh_place(_hh_page(address={"addressLocality": "Nelsonville"}), HH_URL))
        self.assertIsNone(cl.hh_place(_hh_page(address={"addressLocality": "McArthur"}), HH_URL))
        self.assertIsNone(cl.hh_place(_hh_page(name="AMVETS Post 1776"), HH_URL))
        self.assertIsNone(cl.hh_place(_hh_page(**{"@type": "ItemList"}), HH_URL))
        e = cl.hh_place(_hh_page(address={"addressLocality": "Rockbridge"}), HH_URL)
        self.assertEqual(e["city"], "Rest of Hocking County")

    def test_bureau_page_chain_page_and_first_email_only(self):
        e = cl.hh_place(_hh_page(url=HH_URL, email="brewery33@aol.com OR amystahl66@gmail.com"), HH_URL)
        self.assertEqual((e["website"], e["email"]), ("", "brewery33@aol.com"))
        e = cl.hh_place(_hh_page(url="https://www.dairyqueen.com/en-us/locations/oh/logan/1/"), HH_URL)
        self.assertEqual(e["website"], "")
        e = cl.hh_place(_hh_page(url="https://www.glenlaurel.com/restaurant/?_ga=2.7"), HH_URL)
        self.assertEqual(e["website"], "https://www.glenlaurel.com/restaurant/")

    def _e(self, name, web="", fb="", em="", phone="", addr="", lat=39.54, lon=-82.41, city="Logan"):
        return {"name": name, "website": web, "facebook": fb, "instagram": "", "email": em, "phone": phone,
                "address": addr, "city": city, "lat": lat, "lon": lon}

    def test_clean_clears_other_business_contacts(self):
        out = cl.hh_clean([
            self._e("The Cave", "https://www.captronspiratepizza.com/", "https://www.facebook.com/captronspiratepizza",
                    "Zach@lazylanecabins.com"),
            self._e("Amy's Simple Sandwiches", "https://brewery33.com/food/", "https://www.facebook.com/BR3W3RY",
                    "amystahl66@gmail.com"),
            self._e("Hocking Hills Fudge", fb="https://www.facebook.com/hockinghillsfudge", em="hockinghills@koa.com"),
            self._e("Pearl's", fb="https://www.facebook.com/profile.php?id=454776697893144"),
            self._e("Inn & Spa at Cedar Falls", "http://www.innatcedarfalls.com/restaurant", em="chef@innatcedarfalls.com"),
            self._e("Urban Grille Pub", "https://innatcedarfalls.com/golf/the-urban-grille/"),
        ])
        self.assertEqual([(e["website"], e["facebook"], e["email"]) for e in out[:2]],
                         [("", "", ""), ("", "", "amystahl66@gmail.com")])
        self.assertEqual((out[2]["facebook"], out[2]["email"]), ("https://www.facebook.com/hockinghillsfudge", ""))
        self.assertTrue(out[3]["facebook"])
        self.assertEqual(out[4]["website"], "http://www.innatcedarfalls.com/restaurant")
        self.assertEqual(out[4]["email"], "chef@innatcedarfalls.com")
        self.assertEqual(out[5]["website"], "")

    def test_clean_drops_catering_copy_and_bad_map_points(self):
        out = cl.hh_clean([
            self._e("The Olde Dutch Restaurant - Catering", phone="(740) 385-1000", addr="12729 St. Rt. 664"),
            self._e("The Olde Dutch Restaurant", phone="(740) 385-1000", addr="12791 St. Rt. 664"),
            self._e("Chelle's 33 Diner", lat=40.98, lon=-85.09, city="Rest of Hocking County"),
            self._e("Hungry Buffalo", addr="12762 Grey St", lat=39.529, lon=-82.431),
            self._e("Shamrock Irish Pub", addr="62 E Main St", lat=39.529, lon=-82.431),
        ])
        self.assertEqual([e["name"] for e in out][:1], ["The Olde Dutch Restaurant"])
        self.assertEqual(len(out), 4)
        self.assertEqual([e["lat"] for e in out[1:]], [None, None, None])
        self.assertEqual(out[0]["lat"], 39.54)


class PrefixGuard(unittest.TestCase):
    def test_prefix_only_name_at_other_address_is_not_matched(self):
        e = {"name": "Hocking Hills Bakery", "address": "1317 West Hunter St.", "phone": "(740) 216-4455"}
        self.assertTrue(cl.prefix_only_conflict(e, {"name": "Hocking Hills Bagel Company",
                                                    "address": "40 North Market Street, Logan", "phone": ""}))
        self.assertFalse(cl.prefix_only_conflict(e, {"name": "Hocking Hills Bakery", "address": "1315 Hunter St W",
                                                     "phone": "(740) 216-4455"}))
        self.assertFalse(cl.prefix_only_conflict(e, {"name": "Hocking Hills Bagel Company", "address": "",
                                                     "phone": ""}))
        self.assertTrue(cl.same_line(e, {"address": "", "phone": "740-216-4455"}))


if __name__ == "__main__":
    unittest.main()
