import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import columbus_brandcheck as b  # noqa: E402


def row(name, city="Columbus", **kw):
    r = {"name": name, "city": city, "email": "", "other_emails": "", "instagram": "", "website": "",
         "contact_form_url": "", "form_status": "", "phone": "", "source": "test", "facebook": "", "address": ""}
    r.update(kw)
    return r


class BrandCheck(unittest.TestCase):
    def test_matches(self):
        self.assertTrue(b.matches("eatatjoyas", "Joyas"))
        self.assertTrue(b.matches("lcgoat", "The Goat"))
        self.assertTrue(b.matches("bwwings", "Buffalo Wild Wings"))
        self.assertTrue(b.matches("speedwaystores", "Speedy Cafe"))
        self.assertFalse(b.matches("aldiusa", "Renaldi's Pizzeria"))
        self.assertFalse(b.matches("joeandmimispizzeria", "Los Mariachis 2"))

    def test_chain_site_and_account_on_other_venue(self):
        rows = [row("Aldi", "Delaware", website="https://www.aldi.us/a", instagram="https://www.instagram.com/aldiusa/"),
                row("Renaldi's Pizzeria", website="https://www.aldi.us/b", instagram="https://www.instagram.com/aldiusa/"),
                row("Joyas", website="https://eatatjoyas.com", instagram="https://www.instagram.com/eatatjoyas/")]
        b.check(rows)
        self.assertEqual((rows[1]["website"], rows[1]["instagram"]), ("", ""))
        self.assertIn("Aldi", rows[1]["source"])
        self.assertTrue(rows[0]["website"] and rows[0]["instagram"] and rows[2]["instagram"])

    def test_email_of_other_venue(self):
        rows = [row("Los Mariachis 2", "Chillicothe", email="joeandmimispizzeria@yahoo.com"),
                row("Joe and Mimi's Pizzeria", "Granville"),
                row("India Bistro", "Dublin", email="halalgyrobowl@gmail.com"), row("Halal Gyro Bowl", "Dublin"),
                row("Colonial Tavern", email="www.thedairyshoppe@yahoo.com"),
                row("Main Street Creamery", email="supersportbarbershop@yahoo.com"), row("Super Sport")]
        b.check(rows)
        self.assertEqual(rows[0]["email"], "")
        self.assertEqual(rows[1]["email"], "")  # other town: cleared, not moved
        self.assertEqual((rows[2]["email"], rows[3]["email"]), ("", "halalgyrobowl@gmail.com"))
        self.assertEqual(rows[4]["email"], "")
        self.assertEqual(rows[5]["email"], "supersportbarbershop@yahoo.com")  # names neither venue fully

    def test_same_business_kept(self):
        rows = [row("Galena Brewing Company", email="tech@grizzlybirdbrew.com", instagram="https://www.instagram.com/galenabrew/"),
                row("Grizzlybird Brewing Company", email="tech@grizzlybirdbrew.com", instagram="https://www.instagram.com/galenabrew/")]
        b.check(rows)
        self.assertEqual(rows[1]["instagram"], "https://www.instagram.com/galenabrew/")

    def test_chain_store_page(self):
        rows = [row("The Trattoria", website="http://www.wholefoodsmarket.com/stores/columbus",
                    instagram="https://www.instagram.com/wholefoods/"),
                row("Burger King", website="https://www.bk.com/store-locator/store/restaurant_2597"),
                row("Condado", website="https://condadotacos.com/stores/columbus")]
        b.check(rows)
        self.assertEqual((rows[0]["website"], rows[0]["instagram"]), ("", ""))
        self.assertIn("store page", rows[0]["source"])
        self.assertTrue(rows[1]["website"] and rows[2]["website"])

    def test_food_hall_site_on_tenant(self):
        rows = [row("COLO Market & Oyster Bar", website="https://northmarket.org/", email="info@northmarket.org",
                    instagram="https://www.instagram.com/northmarket/")]
        b.check(rows)
        self.assertEqual((rows[0]["website"], rows[0]["email"], rows[0]["instagram"]), ("", "", ""))

    def test_names(self):
        self.assertEqual(b.clean_name("What to Expect at Our Applebee's Restaurant in Hilliard"), "Applebee's")
        self.assertEqual(b.clean_name("Grand Buffet | Chinese"), "Grand Buffet")


if __name__ == "__main__":
    unittest.main()
