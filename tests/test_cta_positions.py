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

    def test_player_categories_get_gakuchika_band(self):
        html = gs.article_cta_band("sponsor", "技術・戦術", "本文")
        self.assertEqual(positions(html), ["cta_band_gakuchika_player", "cta_band_media"])
        self.assertIn("utm_campaign=gakuchika-template", html)
        self.assertNotIn("応援したい方", html)
        self.check(html)

    def test_other_categories_and_ctas_are_unchanged(self):
        for cat in ("観戦ガイド", "結果まとめ", "進路", "ルール解説", "生活", ""):
            self.assertEqual(positions(gs.article_cta_band("sponsor", cat, "本文")), ["cta_band_sponsor", "cta_band_media"])
        self.assertEqual(positions(gs.article_cta_band("career", "技術・戦術", "本文")), ["cta_band_career"])

    def test_no_double_gakuchika_band(self):
        body = f"本文 {gs.GAKUCHIKA_URL} 本文"
        self.assertEqual(positions(gs.article_cta_band("sponsor", "技術・戦術", body))[0], "cta_band_sponsor")

    def test_shukatsu_band_position_is_unchanged(self):
        self.assertEqual(positions(gs.shukatsu_cta_band()), ["shukatsu_cta_band"])
        self.assertEqual(positions(gs.shukatsu_cta_band("shukatsu_cta_band_team")), ["shukatsu_cta_band_team"])


if __name__ == "__main__":
    unittest.main()
