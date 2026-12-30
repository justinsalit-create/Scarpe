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


if __name__ == "__main__":
    unittest.main()
