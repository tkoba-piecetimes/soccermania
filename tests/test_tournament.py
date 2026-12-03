import json
import sys
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import fetch_incare
import tournament

JST = tournament.JST


def match(no, home, away, date="2026-12-01", time="11:00", hs=None, as_=None, **kw):
    m = {"no": no, "stage": None, "group": None, "date": date, "time": time, "venue": "会場",
         "home": home, "home_label": None, "away": away, "away_label": None,
         "home_score": hs, "away_score": as_, "extra_time": False, "pk": None}
    m.update(kw)
    return m


def sample():
    return {
        "id": "x-2026", "name": "全国大会", "nickname": "全国", "full_name": "第1回 全国大会", "edition": "第1回",
        "year": 2026, "sport": "Soccer", "as_of": "2026-12-04T02:21:48+09:00",
        "sources": [{"label": "公式", "url": "https://example.com/"}],
        "rounds": [
            {"id": "r1", "name": "1回戦", "note": "", "groups": [], "knockout": [
                match(1, "A大学", "B大学", hs=3, as_=3, pk=[5, 4], extra_time=True),
                match(2, "C大学", "D大学", hs=1, as_=0, extra_time=True),
                match(3, "E大学", "F大学", date=None, time=None)]},
            {"id": "r2", "name": "決勝ラウンド", "note": "", "knockout": [
                match(9, None, None, date="2026-12-19", time="12:00", home_label="No.7の勝者", away_label="No.8の勝者")],
             "groups": [{"id": "g", "name": "Aグループ", "matches": [
                 match(5, "A大学", "C大学", date="2026-12-02", hs=2, as_=1, group="Aグループ", stage="第1節"),
                 match(6, "B大学", "D大学", date="2026-12-03", time="11:00", group="Aグループ", stage="第1節")],
                 "standings": [{"rank": 1, "team": "A大学", "points": 3, "played": 1, "won": 1, "drawn": 0,
                                "lost": 0, "gf": 2, "ga": 1, "gd": 1}]}]},
        ],
        "entrants": [{"team": "A大学", "region": "関東", "slot": "第1代表", "qualification": "関東地区第1代表", "start_round": "決勝ラウンド"},
                     {"team": "B大学", "region": "関西", "slot": "第1代表", "qualification": "関西地区第1代表", "start_round": "1回戦"}],
        "byes": [{"team": "A大学", "skips": "1回戦", "starts": "決勝ラウンド"}],
    }


class Status(unittest.TestCase):
    def test_status(self):
        m = match(1, "A", "B", date="2026-12-01", time="11:00")
        self.assertEqual(tournament.status(m, datetime(2026, 12, 1, 10, 0, tzinfo=JST)), "upcoming")
        self.assertEqual(tournament.status(m, datetime(2026, 12, 1, 13, 59, tzinfo=JST)), "upcoming")
        self.assertEqual(tournament.status(m, datetime(2026, 12, 1, 14, 1, tzinfo=JST)), "pending")
        self.assertEqual(tournament.status(match(1, "A", "B", hs=0, as_=0), datetime(2027, 1, 1, tzinfo=JST)), "finished")
        self.assertEqual(tournament.status(match(1, "A", "B", date=None, time=None), datetime(2026, 12, 1, tzinfo=JST)), "tbd")

    def test_utc_clock_is_converted_to_jst(self):
        from datetime import timezone
        m = match(1, "A", "B", date="2026-12-04", time="11:00")   # 日本時間 11:00 開始
        utc = timezone.utc
        self.assertEqual(tournament.status(m, datetime(2026, 12, 4, 1, 0, tzinfo=utc)), "upcoming")    # 日本時間 10:00
        self.assertEqual(tournament.status(m, datetime(2026, 12, 4, 4, 30, tzinfo=utc)), "upcoming")   # 13:30 は試合後の3時間以内
        self.assertEqual(tournament.status(m, datetime(2026, 12, 4, 5, 30, tzinfo=utc)), "pending")    # 14:30
        late = match(1, "A", "B", date="2026-12-04", time="14:00")
        self.assertEqual(tournament.status(late, datetime(2026, 12, 3, 16, 0, tzinfo=utc)), "upcoming")  # 日本時間 12/4 01:00
        html = tournament.next_html(sample(), datetime(2026, 12, 3, 5, 0, tzinfo=utc), None)  # 日本時間 12/3 14:00
        self.assertNotIn("<td>2 - 1", html)

    def test_pending_match_leaves_next_list(self):
        data = sample()
        now = datetime(2026, 12, 3, 20, 0, tzinfo=JST)   # No.6（12/3 11:00）は3時間を過ぎている
        html = tournament.next_html(data, now, None)
        self.assertNotIn("12月3日", html)

    def test_time_unknown_waits_until_end_of_day(self):
        m = match(1, "A", "B", date="2026-12-01", time=None)
        self.assertEqual(tournament.status(m, datetime(2026, 12, 1, 22, tzinfo=JST)), "upcoming")
        self.assertEqual(tournament.status(m, datetime(2026, 12, 2, 3, tzinfo=JST)), "pending")

    def test_score_text(self):
        self.assertEqual(tournament.score_text(match(1, "A", "B", hs=1, as_=2)), "1 - 2")
        self.assertEqual(tournament.score_text(match(1, "A", "B", hs=1, as_=0, extra_time=True)), "1 - 0（延長）")
        self.assertEqual(tournament.score_text(match(1, "A", "B", hs=3, as_=3, pk=[5, 4], extra_time=True)), "3 - 3（PK 5-4）")
        self.assertEqual(tournament.score_text(match(1, "A", "B")), "")


class Render(unittest.TestCase):
    now = datetime(2026, 12, 3, 20, 0, tzinfo=JST)

    def test_sections(self):
        html = tournament.render_sections(sample(), self.now, team_link=lambda n: "../t/" if n == "A大学" else None)
        self.assertIn("3 - 3（PK 5-4）", html)
        self.assertIn("1 - 0（延長）", html)
        self.assertIn("日程未定", html)                      # 日程未定の試合
        self.assertIn('<span class="note">未定</span></td>', html)  # 時間未定
        self.assertIn("結果反映待ち", html)                   # 12/3 11:00 の試合は結果が無い
        self.assertIn("No.7の勝者", html)                    # 未確定の枠はラベルで出す
        self.assertIn("1回戦を免除され、決勝ラウンドから出場: A大学", html)
        self.assertIn('<a href="../t/">A大学</a>', html)
        self.assertIn("決勝ラウンド Aグループ 順位", html)

    def test_next_label_has_round_name_only_when_multiple_rounds(self):
        data = sample()
        html = tournament.next_html(data, datetime(2026, 12, 2, 12, 0, tzinfo=JST), None)
        self.assertIn("決勝ラウンド Aグループ 第1節", html)
        self.assertIn("1回戦", html)
        data["rounds"] = data["rounds"][1:]
        html = tournament.next_html(data, datetime(2026, 12, 2, 12, 0, tzinfo=JST), None)
        self.assertIn("Aグループ 第1節", html)
        self.assertNotIn("決勝ラウンド Aグループ", html)

    def test_jsonld_names_include_round(self):
        body = json.loads(tournament.jsonld(sample(), "https://s.jp/", "https://s.jp/x/").split(">", 1)[1].rsplit("<", 1)[0])
        names = [e["name"] for e in body["subEvent"]]
        self.assertIn("全国2026 決勝ラウンド Aグループ 第1節 A大学 vs C大学", names)
        self.assertIn("全国2026 1回戦 A大学 vs B大学", names)

    def test_display_order_and_standings_next_to_round(self):
        data = sample()
        data["display_order"] = ["r2", "r1"]
        html = tournament.results_html(data, self.now, None)
        self.assertLess(html.index("<h3>決勝ラウンド</h3>"), html.index("<h3>1回戦</h3>"))
        self.assertLess(html.index("決勝ラウンド Aグループ 順位"), html.index("<h3>1回戦</h3>"))
        del data["display_order"]
        html = tournament.results_html(data, self.now, None)
        self.assertLess(html.index("<h3>1回戦</h3>"), html.index("<h3>決勝ラウンド</h3>"))

    def test_next_matches_exclude_finished(self):
        html = tournament.next_html(sample(), datetime(2026, 12, 2, 12, 0, tzinfo=JST), None)
        self.assertIn("B大学", html)
        self.assertNotIn("3 - 3", html)

    def test_overrides_only_fill_unresolved_slots(self):
        data = sample()
        data["rounds"][1]["knockout"][0].update(home="X大学", home_label=None)
        tournament.apply_overrides(data, {"matches": {"9": {"home": "Y大学", "away": "Z大学", "source": "https://example.com/p"}}})
        m = data["rounds"][1]["knockout"][0]
        self.assertEqual((m["home"], m["away"]), ("X大学", "Z大学"))

    def test_jsonld(self):
        ld = tournament.jsonld(sample(), "https://s.jp/", "https://s.jp/x-2026/")
        body = json.loads(ld[len('<script type="application/ld+json">'):-len("</script>")])
        self.assertEqual(body["@type"], "SportsEvent")
        self.assertEqual(body["startDate"], "2026-12-01")
        self.assertTrue(all("homeTeam" in e for e in body["subEvent"]))

    def test_load_requires_as_of_and_sources(self):
        with TemporaryDirectory() as d:
            p = Path(d) / "t.json"
            data = sample()
            del data["as_of"]
            p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(ValueError):
                tournament.load(p)
            self.assertIsNone(tournament.load(Path(d) / "none.json"))


class JfaParser(unittest.TestCase):
    """JFAの schedule.json / fight.json の形（最小の断片）。"""
    known = {"A大学", "B大学"}

    def raw(self, **score):
        return {"matchTypeName": "第1節", "matchNumber": "2", "matchDate": "2026/11/28", "matchTime": "13:00",
                "venueFullName": "競技場", "homeTeamName": "A大学", "homeTeamQualificationDescription": "関東地区第１代表",
                "awayTeamName": "B大学", "awayTeamQualificationDescription": "関西地区第４代表", "score": score}

    def test_pk_and_extra_time(self):
        m = fetch_incare.parse_match(self.raw(homeScore="3", awayScore="3", exMatch=True, homePKScore="5", awayPKScore="4"), self.known)
        self.assertEqual((m["home_score"], m["away_score"], m["pk"], m["extra_time"]), (3, 3, [5, 4], True))
        self.assertEqual(m["date"], "2026-11-28")
        self.assertEqual(m["home_label"], "関東地区第1代表")

    def test_not_played_and_undecided_date(self):
        r = self.raw(homeScore="", awayScore="")
        r.update(matchDate="未定", matchTime="未定")
        m = fetch_incare.parse_match(r, self.known)
        self.assertIsNone(m["home_score"])
        self.assertIsNone(m["date"])
        self.assertIsNone(m["time"])

    def test_placeholder_team(self):
        r = self.raw(homeScore="", awayScore="")
        r.update(homeTeamName="Aグループ1位 ", homeTeamQualificationDescription="")
        m = fetch_incare.parse_match(r, self.known)
        self.assertIsNone(m["home"])
        self.assertEqual(m["home_label"], "Aグループ1位")

    def test_standings(self):
        fight = {"competitionStanding": {"team": [
            {"rank": "1", "teamAbbreviatedName": "A大(関東地区第１代表)", "winPoint": "3", "games": "1", "win": "1",
             "tie": "0", "lost": "0", "getScorePoint": "2", "lostScorePoint": "1", "getLostSum": "+1"}]}}
        rows = fetch_incare.parse_standings(fight, {"関東地区第1代表": "A大学"})
        self.assertEqual(rows[0]["team"], "A大学")
        self.assertEqual((rows[0]["points"], rows[0]["gd"]), (3, 1))
        with self.assertRaises(ValueError):
            fetch_incare.parse_standings(fight, {})


class FetchFailure(unittest.TestCase):
    def test_failure_keeps_previous_file(self):
        with TemporaryDirectory() as d:
            out = Path(d) / "incare-2026.json"
            out.write_text('{"keep": true, "rounds": []}', encoding="utf-8")
            orig_out, orig_build = fetch_incare.OUT, fetch_incare.build
            fetch_incare.OUT = out
            fetch_incare.build = lambda now: (_ for _ in ()).throw(OSError("接続できません"))
            try:
                fetch_incare.main()
            finally:
                fetch_incare.OUT, fetch_incare.build = orig_out, orig_build
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["keep"], True)


class RelatedReads(unittest.TestCase):
    def test_tournament_page_has_related_reads_without_holdout_slugs(self):
        import json
        import generate_site as gs
        import related
        hold = related.holdout_slugs()
        articles = [{"slug": f"a{i}", "title": f"全国大会の見どころ{i}", "category": "観戦ガイド", "date": "2026-11-01",
                     "description": "全国大会", "tags": []} for i in range(6)]
        articles += [{"slug": s, "title": "全国大会の比較中記事", "category": "観戦ガイド", "date": "2026-11-01",
                      "description": "全国大会", "tags": []} for s in hold]
        html = gs.tournament_related(["全国"], articles, "../", "")
        self.assertIn("関連する読みもの", html)
        for s in hold:
            self.assertNotIn(f"articles/{s}/", html)


if __name__ == "__main__":
    unittest.main()
