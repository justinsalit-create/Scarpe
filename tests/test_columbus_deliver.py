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


if __name__ == "__main__":
    unittest.main()
