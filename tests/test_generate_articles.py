import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import generate_articles as g


def m(d, status="played", home="A", away="B", hs=1, as_=0):
    return {"date": d, "status": status, "home": home, "away": away, "home_slug": home.lower(),
            "away_slug": away.lower(), "home_score": hs if status == "played" else None,
            "away_score": as_ if status == "played" else None, "venue": "", "time": ""}


def league(matches, region="関西"):
    return {"code": "kanto-1-2026" if region == "関東" else "kansai-1-2026", "matches": matches,
            "standings": {"総合": [{"rank": 1, "team": "A", "slug": "a", "points": 3, "goal_diff": "+1"}]},
            "meta": {"league": "テストリーグ", "region": region, "fetched_at": "2026-10-20T00:00:00",
                     "source": "連盟", "source_url": "https://example.com/"}}


class Settled(unittest.TestCase):
    def slugs(self, matches, today, **kw):
        return [c["slug"] for c in g.league_candidates(league(matches, **kw), today)]

    def test_latest_weekend_is_published_when_next_weekend_is_only_scheduled(self):
        ms = [m("2026-10-03"), m("2026-10-04"), m("2026-10-10"), m("2026-10-11"),
              m("2026-10-17", "scheduled"), m("2026-10-18", "scheduled")]
        got = self.slugs(ms, date(2026, 10, 12))
        self.assertEqual(got, ["review-kansai-1-20261003", "review-kansai-1-20261010"])

    def test_waits_while_a_match_of_the_same_weekend_has_no_result(self):
        ms = [m("2026-10-10"), m("2026-10-11"), m("2026-10-11", "scheduled")]
        self.assertEqual(self.slugs(ms, date(2026, 10, 12)), [])

    def test_waits_for_undated_match_while_recent_but_not_for_old_clusters(self):
        ms = [m("2026-10-10"), m("2026-10-10"), m("2026-10-11"), m(None, "scheduled")]
        self.assertEqual(self.slugs(ms, date(2026, 10, 12)), [])
        self.assertEqual(self.slugs(ms, date(2026, 12, 1)), ["review-kansai-1-20261010"])

    def test_scheduled_match_three_days_after_does_not_block(self):
        ms = [m("2026-10-10"), m("2026-10-11"), m("2026-10-14", "scheduled")]
        self.assertEqual(self.slugs(ms, date(2026, 10, 12)), ["review-kansai-1-20261010"])

    def test_minimum_matches(self):
        self.assertEqual(self.slugs([m("2026-10-10")], date(2026, 10, 11)), [])
        two = [m("2026-10-10"), m("2026-10-11")]
        self.assertEqual(self.slugs(two, date(2026, 10, 12)), ["review-kansai-1-20261010"])   # 最終日から21日以内
        self.assertEqual(self.slugs(two, date(2026, 11, 20)), [])                              # 古い2試合は出さない
        three = [m("2026-10-10"), m("2026-10-11"), m("2026-10-11")]
        self.assertEqual(self.slugs(three, date(2026, 11, 20)), ["review-kansai-1-20261010"])  # 3試合以上は古くても出す

    def test_kanto_round_numbers_keep_original_order(self):
        ms = [m("2026-10-03"), m("2026-10-04"), m("2026-10-10"), m("2026-10-11"), m("2026-10-17", "scheduled")]
        self.assertEqual(self.slugs(ms, date(2026, 10, 12), region="関東"),
                         ["review-kanto-1-sec01", "review-kanto-1-sec02"])


if __name__ == "__main__":
    unittest.main()
