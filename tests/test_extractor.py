from unittest import TestCase

from extractor import extract


class GuidanceExtractionTests(TestCase):
    def test_range_units_and_older_range(self):
        rows = extract("""<div>We raised our full-year 2025 revenue guidance to
          $1.05–$1.10 billion, from $970 million to $1.03 billion previously.</div>""")
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual((r["year"], r["low"], r["high"], r["prior_low"], r["prior_high"]),
                         (2025, 1.05e9, 1.10e9, 970e6, 1.03e9))
        self.assertIn("970 million", r["evidence"])

    def test_from_to_range_order(self):
        r = extract("Adjusted FY2026 total revenue guidance from $20–$22m to $19–$21m.")[0]
        self.assertEqual((r["low"], r["prior_low"]), (19e6, 20e6))

    def test_labels_in_table(self):
        html = """<table>
        <tr><th></th><th>Third quarter 2025 guidance</th><th>Full year 2025 guidance</th></tr>
        <tr><td>Total revenues ($ in millions)</td><td>$40–$44</td><td>$180–$190</td></tr>
        </table>"""
        r = extract(html)[0]
        self.assertEqual((r["low"], r["high"], r["prior_low"]), (180e6, 190e6, None))

    def test_quarter_and_ambiguities(self):
        excluded = [
            "For Q3 FY2025, we expect revenue between $40 and $43 million.",
            "We expect full-year 2025 cloud net revenue of $71–$72 million.",
            "For FY2025, we expect subscription revenue of $71–$72 million.",
            "We are withdrawing FY2025 revenue guidance of $100–$120 million.",
            "Our FY2025 revenue guidance is C$1.0–C$1.1 billion.",
            "Full-year 2025 revenue growth guidance is 10% to 12%, with EPS of $1–$2.",
            "We expect FY2025 revenue between $20–$22 million on a pro forma basis.",
            "FY2025 revenue guidance increased from $5 million to $8 million.",
            "For FY2025, we expect EPS of $1–$2 with higher revenue.",
            "For FY2025, we expect revenue of $1.2 billion, and adjusted EBITDA of $10–$11 million.",
        ]
        for statement in excluded:
            with self.subTest(statement=statement):
                self.assertEqual(extract(statement), [])

    def test_no_choosing_between_conflicting_statements(self):
        result = extract("Full year 2025 revenue guidance is $40–$43m.\n"
                         "Full year 2025 revenue guidance is $42–$43m.")
        self.assertEqual(result, [])

    def test_explicit_solo_year_after_quarter_and_prior_year_comparison(self):
        text = ("For the second quarter of 2025, we expect net revenue of $20–$24 million.\n"
                "For 2025, we expect net revenue of $100–$110 million.\n"
                "Our long-term plan doubles 2021 net revenue of $20 million to $40 million by 2028.")
        result = extract(text)
        self.assertEqual([(r["year"], r["low"], r["high"]) for r in result],
                         [(2025, 100e6, 110e6)])

    def test_heading_and_from_range_to_range(self):
        text = ("Full-Year 2025 Ending December 31, 2025:\n"
                "Updating GAAP Total Revenues from $90–$95 million to a range of $91–$94 million.")
        row = extract(text)[0]
        self.assertEqual((row["low"], row["high"], row["prior_low"], row["prior_high"]),
                         (91e6, 94e6, 90e6, 95e6))

    def test_exclude_revised_consolidation_perimeter(self):
        text = ("We updated full-year 2024 guidance to reflect the removal of the sold business. "
                "We now expect full-year 2024 revenue between $60 and $65 million.")
        self.assertEqual(extract(text), [])
