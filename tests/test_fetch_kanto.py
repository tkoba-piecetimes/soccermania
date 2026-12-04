import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import fetch_kanto as fk

LABEL = "リーグ2部"


def report(rows, intro="10月22日(木)に全試合が行われた。"):
    """節ページ（マッチレポート）の最小の断片。rows は (本文1行, 得点者) のリスト。"""
    body = "".join(f"<p>{line}<br />　{scorers}</p>" for line, scorers in rows)
    return f"<div><p>{intro}</p></div><h2>全試合結果と得点者</h2>{body}<style>x</style>"


def parsed(rows, sec, intro="10月22日(木)に全試合が行われた。"):
    ms = fk.parse_section(report(rows, intro), LABEL, f"https://example.com/{sec}/")
    for m in ms:
        m["_sec"] = f"https://example.com/{sec}/"
    return ms


def news(home, away, hs, as_, date="2026-10-22"):
    return {"home": home, "away": away, "home_score": hs, "away_score": as_, "date": date, "half": (0, 0)}


ROW_A = ("産業能率大学　2(1-0)1　拓殖大学", "得点者)【産能大】山下×2【拓大】岡本")
ROW_B = ("立正大学　3(1-0)0　専修大学", "得点者)【立正大】田原×3")
ROW_C = ("慶應義塾大学　1(0-0)0　流通経済大学", "得点者)【慶大】三浦")


class ScorerHeading(unittest.TestCase):
    def test_spaced_heading_does_not_break_parsing(self):
        rows = [("産業能率大学　2(1-0)1　慶應義塾大学", "得 点者）【産能大】山下×2【慶大】三浦")]
        ms = parsed(rows, "sec_13")
        self.assertEqual([(m["home"], m["away"], m["home_score"], m["away_score"]) for m in ms],
                         [("産業能率大学", "慶應義塾大学", 2, 1)])
        self.assertEqual(ms[0]["_raw"]["scorers"], "）【産能大】山下×2【慶大】三浦")

    def test_normal_heading(self):
        ms = parsed([ROW_A], "sec_01")
        self.assertEqual((ms[0]["home"], ms[0]["home_score"], ms[0]["date"]), ("産業能率大学", 2, "2026-10-22"))


class Rules(unittest.TestCase):
    def test_rule1_repeated_rows_in_later_section_are_dropped(self):
        first = parsed([ROW_A, ROW_B], "sec_16", "10月18日(日)に全試合が行われた。")
        second = parsed([ROW_A, ROW_B, ROW_C], "sec_17")
        out = fk.drop_repeated_rows(first + second, LABEL)
        self.assertEqual(len(out), 3)                      # A・B は先の節だけ、C は後の節に残る
        self.assertEqual([m["_sec"].rsplit("/", 2)[-2] for m in out], ["sec_16", "sec_16", "sec_17"])

    def test_rule1_needs_same_scorers(self):
        other = ("産業能率大学　2(1-0)1　拓殖大学", "得点者)【産能大】別の選手×2【拓大】岡本")
        out = fk.drop_repeated_rows(parsed([ROW_A], "sec_01") + parsed([other], "sec_02"), LABEL)
        self.assertEqual(len(out), 2)

    def test_rule2_drops_unconfirmed_row_when_team_appears_twice(self):
        extra = ("産業能率大学　0(0-0)0　立正大学", "得点者)なし")
        ms = parsed([ROW_A, extra], "sec_03")
        out = fk.drop_unconfirmed_in_section(ms, [news("産業能率大学", "拓殖大学", 2, 1)], LABEL)
        self.assertEqual([(m["home"], m["away"]) for m in out], [("産業能率大学", "拓殖大学")])

    def test_rule2_keeps_all_when_news_cannot_confirm(self):
        extra = ("産業能率大学　0(0-0)0　立正大学", "得点者)なし")
        ms = parsed([ROW_A, extra], "sec_03")
        self.assertEqual(len(fk.drop_unconfirmed_in_section(ms, [], LABEL)), 2)
        # 両方がニュースにあるときは（延期分で同じチームが2試合ある場合）どちらも残す
        both = [news("産業能率大学", "拓殖大学", 2, 1), news("産業能率大学", "立正大学", 0, 0)]
        self.assertEqual(len(fk.drop_unconfirmed_in_section(ms, both, LABEL)), 2)

    def test_rule3_undated_twin_is_merged_into_dated(self):
        dated = parsed([ROW_A], "sec_16", "10月18日(日)に全試合が行われた。")
        undated = parsed([ROW_A], "sec_17", "試合結果です。")
        self.assertIsNone(undated[0]["date"])
        out = fk.merge_undated_twins(undated + dated, LABEL)
        self.assertEqual([m["date"] for m in out], ["2026-10-18"])

    def test_rule3_keeps_reverse_direction(self):
        dated = parsed([ROW_A], "sec_01", "4月4日(土)に行われた。")
        rev = parsed([("拓殖大学　1(0-0)2　産業能率大学", "得点者)x")], "sec_09", "試合結果です。")
        self.assertEqual(len(fk.merge_undated_twins(dated + rev, LABEL)), 2)

    def test_section_order(self):
        urls = [f"https://example.com/div2/{n}/" for n in ("sec_17", "sec_04ex", "sec_04", "sec_03", "sec_16")]
        got = [u.rstrip("/").rsplit("/", 1)[-1] for u in sorted(urls, key=fk.section_order_key)]
        self.assertEqual(got, ["sec_03", "sec_04", "sec_04ex", "sec_16", "sec_17"])


class Reconcile(unittest.TestCase):
    def test_adds_news_only_match_and_fills_dates(self):
        undated = parsed([ROW_A], "sec_16", "試合結果です。")
        n = [news("産業能率大学", "拓殖大学", 2, 1, "2026-10-18"), news("立正大学", "専修大学", 3, 0, "2026-10-22")]
        out = fk.reconcile_with_news(undated, n, LABEL)
        by = {(m["home"], m["away"]): m for m in out}
        self.assertEqual(by[("産業能率大学", "拓殖大学")]["date"], "2026-10-18")
        self.assertEqual(by[("産業能率大学", "拓殖大学")]["note"], "")
        self.assertEqual(by[("立正大学", "専修大学")]["id"], "2026-10-22-rissho-vs-senshu")
        self.assertEqual(by[("立正大学", "専修大学")]["status"], "played")

    def test_keeps_report_when_same_card_has_different_score(self):
        ms = parsed([ROW_A], "sec_07")
        out = fk.reconcile_with_news(ms, [news("産業能率大学", "拓殖大学", 3, 1)], LABEL)
        self.assertEqual([(m["home_score"], m["away_score"]) for m in out], [(2, 1)])

    def test_dated_report_match_keeps_its_date(self):
        ms = parsed([ROW_A], "sec_07", "10月18日(日)に全試合が行われた。")
        out = fk.reconcile_with_news(ms, [news("産業能率大学", "拓殖大学", 2, 1, "2026-10-19")], LABEL)
        self.assertEqual(out[0]["date"], "2026-10-18")

    def test_finalize_drops_internal_keys_and_orders_by_date(self):
        ms = parsed([ROW_A], "sec_16", "試合結果です。") + parsed([ROW_B], "sec_17")
        out = fk.finalize_matches(ms)
        self.assertEqual([m["date"] for m in out], ["2026-10-22", None])
        self.assertTrue(all(not k.startswith("_") for m in out for k in m))


class NewsParsing(unittest.TestCase):
    TEAMS = {"筑波大学", "明治大学", "日本大学", "法政大学", "日本体育大学", "東海大学", "東洋大学", "駒澤大学",
             "中央大学", "国士舘大学", "早稲田大学", "桐蔭横浜大学"}
    TEAMS2 = {"産業能率大学", "関東学院大学", "東京国際大学", "明治学院大学", "拓殖大学", "慶應義塾大学",
              "神奈川大学", "専修大学", "流通経済大学", "立正大学", "立教大学", "城西大学"}

    def test_lines_without_line_breaks(self):
        text = ("【1部リーグ】\n筑波大学 1(0-1)1 明治大学得点者）【筑波大】大石【明大】大園日本大学 5(2-0)1 法政大学得点者）【日大】國枝"
                "日本体育大学 2(2-1)2 東海大学得点者）【日体大】柏木東洋大学 0(0-0)1 駒澤大学得点者）【駒大】内田(龍)"
                "中央大学 2(2-0)2 国士舘大学得点者）【中大】常藤早稲田大学 3(1-0)0 桐蔭横浜大学得点者）【早大】伊藤(猛)×2")
        out = fk.parse_news_results(text, "2026-10-21", {1: self.TEAMS})
        self.assertEqual([(m["home"], m["away"], m["home_score"], m["away_score"]) for m in out[1]],
                         [("筑波大学", "明治大学", 1, 1), ("日本大学", "法政大学", 5, 1), ("日本体育大学", "東海大学", 2, 2),
                          ("東洋大学", "駒澤大学", 0, 1), ("中央大学", "国士舘大学", 2, 2), ("早稲田大学", "桐蔭横浜大学", 3, 0)])
        self.assertTrue(all(m["date"] == "2026-10-21" for m in out[1]))

    def test_abbreviations_fullwidth_marker_and_day_headers(self):
        text = ("◾️第4節　4月25日(土)\n【1部リーグ】\n桐蔭大 2(2-0)3 早大\n得点者）x\n"
                "【２部リーグ】\n産能大　0(0-0)2　関東大\n得点者）x\n\n"
                "◾️第4節　4月26日(日)\n【２部リーグ】\n明学大　0(0-1)5　東国大\n得点者）x\n東国大 1(0-0)0 立教大")
        out = fk.parse_news_results(text, "2026-04-26", {1: self.TEAMS, 2: self.TEAMS2})
        self.assertEqual([(m["home"], m["away"], m["date"]) for m in out[1]],
                         [("桐蔭横浜大学", "早稲田大学", "2026-04-25")])
        self.assertEqual([(m["home"], m["away"], m["home_score"], m["date"]) for m in out[2]],
                         [("産業能率大学", "関東学院大学", 0, "2026-04-25"),
                          ("明治学院大学", "東京国際大学", 0, "2026-04-26"),
                          ("東京国際大学", "立教大学", 1, "2026-04-26")])

    def test_final_standings_text_is_not_read_as_matches(self):
        text = ("【1部リーグ】\n日本大学 1(0-0)2 東洋大学\n得点者)x\n\n本日(11/15)をもちまして全試合終了いたしました。\n"
                "1部リーグ\n優勝:国士舘大学(25年ぶり10回目の優勝)\n準優勝:日本大学\n第3位:東洋大学\n第12位:駒澤大学(2部リーグ降格)\n")
        out = fk.parse_news_results(text, "2026-11-15", {1: self.TEAMS})
        self.assertEqual(len(out[1]), 1)
        arts = {"1": {"date": "2026-11-15", "title": "t", "text": text}}
        self.assertEqual(fk.official_final_order(arts, 1), ["国士舘大学", "日本大学", "東洋大学", "駒澤大学"])

    def test_title_filter_and_list_parse(self):
        self.assertTrue(fk.is_league_news_title("【結果】『JR東日本カップ2026 第100回関東大学サッカーリーグ戦』第17節1日目"))
        self.assertFalse(fk.is_league_news_title("【結果】『2026年度第59回関東大学サッカー大会（関東大学サッカーリーグ［3部］参入戦）』第3節"))
        self.assertFalse(fk.is_league_news_title("【結果】『JR東日本カップ2025 第99回関東大学サッカーリーグ戦』第22節2日目"))
        html = ('<li class="newsCardList02_item"><time class="newsCardList02_date">2026/10/21</time>'
                '<a href="/news/detail/4306" class="newsCardList02_title">\n<span><u>【結果】『JR東日本カップ2026 '
                '第100回関東大学サッカーリーグ戦』第17節1日目</u></span></a></li><!-- /.newsCardList02_item -->')
        self.assertEqual(fk.parse_news_list(html), [{"id": "4306", "title": "【結果】『JR東日本カップ2026 第100回関東大学サッカーリーグ戦』第17節1日目"}])

    def test_article_parse(self):
        html = ('<time class="pageHeader02_date">2026/10/22</time><div class="postArticle"><p>本文<br />2行目</p></div>'
                '<!-- /.postArticle -->')
        art = fk.parse_news_article(html)
        self.assertEqual(art["date"], "2026-10-22")
        self.assertIn("2行目", art["text"])


class MissingAndRedirects(unittest.TestCase):
    def test_missing_legs(self):
        ms = [{"home": "A", "away": "B"}, {"home": "B", "away": "A"}, {"home": "A", "away": "C"}]
        legs = fk.missing_legs(ms, {"A", "B", "C"})
        pairs = {(x["home"], x["away"]): x["played"] for x in legs}
        self.assertEqual(pairs, {("A", "C"): 1, ("B", "C"): 0})

    def test_redirects_map_old_ids_to_same_card(self):
        old = [{"id": "tbd-a-vs-b", "home_slug": "a", "away_slug": "b", "home_score": 1, "away_score": 0},
               {"id": "2026-10-22-c-vs-d", "home_slug": "c", "away_slug": "d", "home_score": 2, "away_score": 2},
               {"id": "2026-10-01-e-vs-f", "home_slug": "e", "away_slug": "f", "home_score": 0, "away_score": 0}]
        new = [{"id": "2026-10-18-a-vs-b", "home_slug": "a", "away_slug": "b", "home_score": 1, "away_score": 0},
               {"id": "2026-10-01-e-vs-f", "home_slug": "e", "away_slug": "f", "home_score": 0, "away_score": 0}]
        self.assertEqual(fk.match_redirects(old, new), {"tbd-a-vs-b": "2026-10-18-a-vs-b"})   # c-d は行き先が無いので転送しない


class NewsCache(unittest.TestCase):
    def test_second_run_reads_only_unread_articles(self):
        title = "【結果】『JR東日本カップ2026 第100回関東大学サッカーリーグ戦』第%d節"

        def item(i, n):
            return (f'<li class="newsCardList02_item"><time class="newsCardList02_date">2026/10/2{n}</time>'
                    f'<a href="/news/detail/{i}" class="newsCardList02_title"><span><u>{title % n}</u></span></a>'
                    '</li><!-- /.newsCardList02_item -->')

        def article(n):
            return (f'<time class="pageHeader02_date">2026/10/2{n}</time><div class="postArticle">'
                    f'<p>【1部リーグ】<br />本文{n}</p></div><!-- /.postArticle -->')

        pages = {"1": item(4002, 2) + item(4001, 1), "2": item(4000, 0)}
        calls = []

        def fake_fetch(url, *a, **kw):
            calls.append(url)
            if "/news/?page=" in url:
                return pages.get(url.rsplit("=", 1)[1], "")
            return article(int(url.rstrip("/").rsplit("/", 1)[1]) % 10)

        with TemporaryDirectory() as d:
            orig = (fk.fetch, fk.NEWS_CACHE)
            fk.fetch, fk.NEWS_CACHE = fake_fetch, Path(d) / "_cache" / "kanto-news-2026.json"
            try:
                first = fk.fetch_news_articles()
                self.assertEqual(sorted(first), ["4000", "4001", "4002"])
                self.assertEqual(len([c for c in calls if "/detail/" in c]), 3)
                calls.clear()
                second = fk.fetch_news_articles()
                self.assertEqual(sorted(second), ["4000", "4001", "4002"])
                self.assertEqual([c for c in calls if "/detail/" in c], [])       # 記事は取り直さない
                self.assertEqual(len([c for c in calls if "/news/?page=" in c]), 1)  # 既読に当たった1ページ目で止まる
                self.assertTrue(json.loads(fk.NEWS_CACHE.read_text(encoding="utf-8"))["articles"]["4001"]["text"])
            finally:
                fk.fetch, fk.NEWS_CACHE = orig

    def test_list_failure_keeps_saved_articles(self):
        with TemporaryDirectory() as d:
            orig = (fk.fetch, fk.NEWS_CACHE)
            cache = Path(d) / "c.json"
            cache.write_text(json.dumps({"version": 1, "articles": {"1": {"date": "2026-10-01", "title": "t", "text": "x"}}}),
                             encoding="utf-8")
            fk.NEWS_CACHE = cache
            fk.fetch = lambda *a, **kw: (_ for _ in ()).throw(OSError("接続できません"))
            try:
                self.assertEqual(list(fk.fetch_news_articles()), ["1"])
            finally:
                fk.fetch, fk.NEWS_CACHE = orig


class BuildDivision(unittest.TestCase):
    def test_complete_season_flags_missing_pair_and_official_order(self):
        # 3チームの2回戦総当たりのうち、C大学 対 A大学（2試合目）だけ欠けている
        results = [("A大学", "B大学", 1, 0), ("B大学", "A大学", 0, 0), ("A大学", "C大学", 2, 0),
                   ("B大学", "C大学", 1, 1), ("C大学", "B大学", 0, 1)]
        ms = []
        for i, (h, a, hs, as_) in enumerate(results):
            m = fk.make_match(LABEL, h, a, hs, as_, f"2026-10-{i + 1:02d}")
            m["_raw"] = {"half": (0, 0), "scorers": ""}
            m["_sec"] = f"https://example.com/sec_{i}/"
            ms.append(m)
        text = "全試合終了\n2部リーグ\n優勝:A大学\n準優勝:B大学\n第3位:C大学\n"
        out = fk.build_division(2, LABEL, ms, [], {"9": {"date": "2026-11-15", "title": "t", "text": text}})
        self.assertTrue(out["season_complete"])
        self.assertEqual([(x["home"], x["away"], x["played"]) for x in out["missing_legs"]], [("A大学", "C大学", 1)])
        self.assertEqual([e["team"] for e in out["standings"]["総合"]], ["A大学", "B大学", "C大学"])


if __name__ == "__main__":
    unittest.main()
