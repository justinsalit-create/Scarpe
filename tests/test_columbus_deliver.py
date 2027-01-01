import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import columbus_deliver as cd  # noqa: E402


class ExclusiveLanes(unittest.TestCase):
    def test_one_lane_per_business(self):
        rows = [
            {"name": "A", "email": "a@a.com", "website": "https://a.com", "instagram": "", "facebook": ""},
            {"name": "A2", "email": "", "website": "https://www.a.com/loc2", "form_status": "working",
             "contact_form_url": "https://a.com/contact", "instagram": "", "facebook": ""},
            {"name": "B", "email": "", "website": "https://b.com", "form_status": "working",
             "contact_form_url": "https://b.com/contact", "instagram": "https://instagram.com/b", "facebook": ""},
            {"name": "B2", "email": "", "website": "", "instagram": "https://instagram.com/b", "facebook": ""},
            {"name": "C", "email": "", "website": "", "instagram": "https://instagram.com/c", "facebook": ""},
            {"name": "D", "email": "", "website": "", "instagram": "", "facebook": ""},
        ]
        p = cd.split(rows)
        self.assertEqual([r["name"] for r in p["email"]], ["A"])
        self.assertEqual([r["name"] for r in p["form"]], ["B"])
        self.assertEqual([r["name"] for r in p["instagram"]], ["C"])
        self.assertEqual([r["name"] for r in p["none"]], ["D"])


    def test_same_name_and_street_under_two_towns(self):
        rows = [
            {"name": "Casa Patron", "city": "Dublin", "address": "6094 Parkcenter Cir, Dublin, OH 43017",
             "email": "", "website": "https://casa.example", "instagram": "", "facebook": ""},
            {"name": "Casa Patron", "city": "Columbus", "address": "6094 Parkcenter Circle",
             "email": "", "website": "", "instagram": "", "facebook": "https://www.facebook.com/1"},
            {"name": "Casa Patron", "city": "Columbus", "address": "100 Other St",
             "email": "", "website": "", "instagram": "", "facebook": "https://www.facebook.com/2"},
        ]
        p = cd.split(rows)
        self.assertEqual(len(p["websites"]), 1)
        self.assertEqual([r["address"] for r in p["facebook"]], ["100 Other St"])

    def test_legal_suffix_is_same_name(self):
        rows = [
            {"name": "Vicario's Pizza & Pasta", "city": "Bellefontaine", "address": "1141 S Main St", "email": "",
             "website": "https://v.example", "instagram": "", "facebook": ""},
            {"name": "Vicarios Pizza And Pasta Llc", "city": "Bellefontaine", "address": "815 N Main St", "email": "",
             "website": "", "instagram": "", "facebook": "https://www.facebook.com/v"},
        ]
        p = cd.split(rows)
        self.assertEqual((len(p["websites"]), len(p["facebook"])), (1, 0))


if __name__ == "__main__":
    unittest.main()
