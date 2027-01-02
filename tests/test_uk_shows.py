import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import uk_shows as s  # noqa: E402


class AspCategoryTest(unittest.TestCase):
    PAGE = ''.join(f'<label><input type="checkbox" name="categories" value="{v}"/><span class="form__group__title--after">'
                   f'{t}</span></label>' for v, t in [
                       ("d358965b-bf0f-11f0", "Food &amp; Drink (16)"),
                       ("95d823a4-bf12-11f0", "Kitchen & Dining (9)"),
                       ("95d84dff-bf12-11f0", "Crystals & Spiritual Healing (1)"),
                       ("95d8aaaa-bf12-11f0", "Jewellery (40)"),
                       ("d358965b-bf0f-11f0", "Food &amp; Drink (16)"),
                       ("95d8e7b5-bf12-11f0", "Wine, Beer & Spirits (2)")])

    def test_food_drink_kitchen_categories_only(self):
        self.assertEqual(s.asp_categories(self.PAGE), {"d358965b-bf0f-11f0": "Food & Drink",
                                                       "95d823a4-bf12-11f0": "Kitchen & Dining",
                                                       "95d8e7b5-bf12-11f0": "Wine, Beer & Spirits"})

    def test_website_both_templates(self):
        new = ('<div class="m-exhibitor-entry__item__body__contacts__additional__website"> '
               "<h4 class=\"u-text-size-x-large\">Website</h4> <a href='https://www.cocobachocolate.com/' target='_blank'>")
        old = '<a class="btn" aria-label="Visit website" href="https://example.co.uk/?a=1&amp;b=2">'
        self.assertEqual(s.asp_website(new), "https://www.cocobachocolate.com/")
        self.assertEqual(s.asp_website(old), "https://example.co.uk/?a=1&b=2")
        self.assertEqual(s.asp_website("<footer>Exhibition Website by ASP</footer>"), "")

    def test_sources_registered(self):
        self.assertIn("springfair", s.SOURCES)
        self.assertIn("autumnfair", s.SOURCES)


if __name__ == "__main__":
    unittest.main()
