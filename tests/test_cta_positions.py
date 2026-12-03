import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import generate_site as gs


def positions(html):
    return re.findall(r'data-position="([^"]+)"', html)


def click_positions(html):
    return re.findall(r"position:'([^']+)'", html)


class CtaPositions(unittest.TestCase):
    def check(self, html):
        view, click = positions(html), click_positions(html)
        self.assertEqual(len(view), len(set(view)), "同じpositionが2回出ている")
        self.assertEqual(view, click, "表示計測(data-position)とクリック計測のpositionが違う")

    def test_sponsor_block(self):
        html = gs.sponsor_block()
        self.check(html)
        self.assertEqual(set(positions(html)), {f"sponsor_block_{k}" for k in
                                                 ("sponsor", "gakuchika", "shukatsu", "guide", "listing", "media")})

    def test_article_bands_by_kind(self):
        for cta, kind in (("sponsor", "sponsor"), ("shukatsu", "gakuchika"), ("career", "career"), ("listing", "listing")):
            html = gs.article_cta_band(cta)
            self.check(html)
            self.assertIn(f"cta_band_{kind}", positions(html))
        self.assertEqual(positions(gs.article_cta_band("sponsor")), ["cta_band_sponsor", "cta_band_media"])
        self.assertEqual(gs.article_cta_band("none"), "")

    def test_shukatsu_band_position_is_unchanged(self):
        self.assertEqual(positions(gs.shukatsu_cta_band()), ["shukatsu_cta_band"])
        self.assertEqual(positions(gs.shukatsu_cta_band("shukatsu_cta_band_team")), ["shukatsu_cta_band_team"])


if __name__ == "__main__":
    unittest.main()
