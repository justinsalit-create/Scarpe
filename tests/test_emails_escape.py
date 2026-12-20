import unittest

from londonfood import emails


class EscapedNewlineTest(unittest.TestCase):
    def test_json_newline_escape_not_glued_to_email(self):
        page = '{"insert":"\\nhello@sundaycider.com"} text \\tinfo@tinybakery.co.uk'
        self.assertEqual(emails.extract_emails(page), ["hello@sundaycider.com", "info@tinybakery.co.uk"])


if __name__ == "__main__":
    unittest.main()
