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


def women_raw(kind, no, date, time, home, hq, away, aq, venue="J-GREEN堺S1", **score):
    return {"matchTypeName": kind, "matchNumber": str(no), "matchDate": date, "matchTime": time,
            "venueFullName": venue, "homeTeamName": home, "homeTeamQualificationDescription": hq,
            "awayTeamName": away, "awayTeamQualificationDescription": aq,
            "score": score or {"homeScore": "", "awayScore": ""}}


WOMEN_SCHEDULE = {"matchScheduleList": {"competitionName": "第35回全日本大学女子サッカー選手権大会", "matchSchedule": [
    # 全角数字の区分・出場資格（「第１代表」）と、地域に「地区」が付かない書き方
    women_raw("１回戦", 1, "2026/12/23", "11:00", "福岡大学", "九州第１代表／福岡", "新潟経営大学", "北信越第２代表／新潟"),
    women_raw("１回戦", 2, "2026/12/23", "11:00", "札幌大学", "北海道代表／北海道", "四国大学", "四国代表／徳島"),
    women_raw("２回戦", 9, "2026/12/25", "11:00", "山梨学院大学", "関東第１代表／山梨", "No.1の勝者 ", ""),
    women_raw("準々決勝", 17, "2026/12/27", "11:00", "No.9の勝者 ", "", "No.10の勝者 ", ""),
    women_raw("決勝戦", 23, "2027/01/05", "13:00", "No.21の勝者 ", "", "No.22の勝者 ", "", venue="味の素フィールド西が丘"),
]}}


class WomenParser(unittest.TestCase):
    def build(self):
        return fetch_incare.build_women(WOMEN_SCHEDULE, datetime(2026, 12, 4, 21, 0, tzinfo=JST))

    def test_rounds_and_matches(self):
        d = self.build()
        self.assertEqual([r["name"] for r in d["rounds"]], ["1回戦", "2回戦", "準々決勝", "決勝"])
        self.assertEqual([r["id"] for r in d["rounds"]], ["r1", "r2", "qf", "final"])
        r1 = d["rounds"][0]["knockout"]
        self.assertEqual((r1[0]["home"], r1[0]["away"], r1[0]["date"], r1[0]["time"], r1[0]["venue"]),
                         ("福岡大学", "新潟経営大学", "2026-12-23", "11:00", "J-GREEN堺S1"))
        self.assertIsNone(r1[0]["stage"])
        r2 = d["rounds"][1]["knockout"][0]
        self.assertEqual((r2["home"], r2["away"], r2["away_label"]), ("山梨学院大学", None, "No.1の勝者"))
        self.assertEqual(d["rounds"][-1]["knockout"][0]["date"], "2027-01-05")

    def test_entrants_region_slot_and_byes(self):
        d = self.build()
        ents = {e["team"]: e for e in d["entrants"]}
        self.assertEqual((ents["福岡大学"]["region"], ents["福岡大学"]["slot"]), ("九州", "第1代表"))
        self.assertEqual((ents["札幌大学"]["region"], ents["札幌大学"]["slot"]), ("北海道", "代表"))
        self.assertEqual(ents["福岡大学"]["qualification"], "九州第1代表／福岡")
        self.assertEqual(ents["山梨学院大学"]["start_round"], "2回戦")
        self.assertEqual(d["byes"], [{"team": "山梨学院大学", "skips": "1回戦", "starts": "2回戦"}])
        self.assertEqual([e["region"] for e in d["entrants"]][:2], ["北海道", "関東"])   # 地域順
        self.assertEqual(len(d["entrants"]), 5)   # 校名が未確定の枠は出場校に入れない

    def test_organizer_and_sources(self):
        d = self.build()
        self.assertEqual(d["organizer"], "公益財団法人日本サッカー協会・一般財団法人全日本大学女子サッカー連盟")
        self.assertTrue(all(s["url"].startswith("https://www.jfa.jp/match/university_womens_2026/") for s in d["sources"]))

    def test_unknown_round_name_is_an_error(self):
        bad = {"matchScheduleList": {"competitionName": "x", "matchSchedule": [
            women_raw("三位決定戦", 1, "2026/12/23", "11:00", "福岡大学", "九州第１代表／福岡", "札幌大学", "北海道代表／北海道")]}}
        with self.assertRaises(ValueError):
            fetch_incare.build_women(bad, datetime(2026, 12, 4, tzinfo=JST))

    def test_failure_keeps_previous_file(self):
        with TemporaryDirectory() as d:
            out = Path(d) / "incare-women-2026.json"
            out.write_text('{"keep": true, "rounds": []}', encoding="utf-8")
            orig_out, orig_fetch = fetch_incare.WOMEN_OUT, fetch_incare.fetch
            fetch_incare.WOMEN_OUT = out
            fetch_incare.fetch = lambda *a, **kw: (_ for _ in ()).throw(OSError("接続できません"))
            try:
                fetch_incare.main_women()
            finally:
                fetch_incare.WOMEN_OUT, fetch_incare.fetch = orig_out, orig_fetch
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["keep"], True)


class WomenPage(unittest.TestCase):
    """女子の大会ページ: ナビに入れない・チーム名にリンクを付けない・男子ページと案内し合う。"""

    def setUp(self):
        import generate_site as gs
        self.gs = gs
        self.saved = (list(gs._tournaments), list(gs._team_pages.items()), list(gs.NAV_ITEMS), gs.SITE, gs._sitemap_paths[:])

    def tearDown(self):
        gs = self.gs
        gs._tournaments[:] = self.saved[0]
        gs._team_pages.clear()
        gs._team_pages.update(dict(self.saved[1]))
        gs.NAV_ITEMS[:] = self.saved[2]
        gs.SITE = self.saved[3]
        gs._sitemap_paths[:] = self.saved[4]

    def test_page(self):
        gs = self.gs
        women = fetch_incare.build_women(WOMEN_SCHEDULE, datetime(2026, 12, 4, 21, 0, tzinfo=JST))
        men = sample()
        men["entrants"] = []
        confs = {c["id"]: c for c in gs.TOURNAMENTS}
        self.assertIsNone(confs["incare-women-2026"]["nav"])
        self.assertIs(confs["incare-women-2026"]["team_links"], False)
        # 男子に同名のチームページがあっても、女子のページはリンクしない
        gs._team_pages.clear()
        gs._team_pages["福岡大"] = "kanto-1-2026/clubs/fukuoka/index.html"
        gs._tournaments[:] = [{"conf": dict(confs["incare-2026"]), "data": men},
                              {"conf": dict(confs["incare-women-2026"]), "data": women}]
        nav_before = list(gs.NAV_ITEMS)
        with TemporaryDirectory() as d:
            gs.SITE = Path(d)
            gs._sitemap_paths.clear()
            gs.build_tournaments([], {"fetched_at": "2026-12-04T21:00:00", "source": "x", "source_url": "https://example.com/"})
            w = (Path(d) / "incare-women-2026" / "index.html").read_text(encoding="utf-8")
            m = (Path(d) / "incare-2026" / "index.html").read_text(encoding="utf-8")
        main = w[w.index("<main>"):w.index("</main>")]
        self.assertNotIn("kanto-1-2026/clubs", main)
        self.assertNotIn("当サイトにチームページがある学校はリンクしています", main)
        self.assertIn("福岡大学", main)
        self.assertIn('href="../incare-2026/index.html"', main)       # 男子へ1行で案内
        self.assertIn("男子の大会は", main)
        self.assertIn('href="../incare-women-2026/index.html"', m)    # 女子へ1行で案内
        self.assertEqual(nav_before, gs.NAV_ITEMS)
        note = gs.tournament_note("../")                               # トップ・リーグトップの案内には、ナビのある大会だけ出す
        self.assertIn("incare-2026/", note)
        self.assertNotIn("incare-women-2026", note)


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
