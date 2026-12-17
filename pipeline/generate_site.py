# -*- coding: utf-8 -*-
"""data/leagues/ の正規化JSONから静的サイト「サッカーマニア」（site/）を生成する。

URL構造:
  site/index.html                     ポータルトップ（地区別リーグ一覧・最新結果）
  site/<league>/index.html            リーグトップ（最新結果・日程・順位）
  site/<league>/schedule/ 等          リーグ別の日程・順位表・チーム一覧・記録室
  site/<league>/clubs/<slug>/         チームページ
  site/<league>/matches/<id>/         試合ページ
  site/articles/ glossary/ videos/    全リーグ共通コンテンツ（現状は空でも動作する）
"""
import json
import re
import shutil
from datetime import date, datetime
from html import escape
from pathlib import Path

import lastmod
import postprocess
import related
import standings_nav
import tournament

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SITE = ROOT / "site"
ASSETS = ROOT / "assets"
CONTENT = ROOT / "content" / "articles"
DIAGRAMS = ASSETS / "diagrams"          # 記事内SVG図（![キャプション](diagram:slug)）
GLOSSARY_FILE = DATA / "glossary.json"  # 用語辞典（自動説明）。無ければ機能オフ
GLOSSARY_MAX_PER_ARTICLE = 20

SITE_BASE = "https://soccermania.jp/"
GA_MEASUREMENT_ID = "G-WMQZ0KJ7H5"  # サッカーマニア専用GA4プロパティ（549901664）
GSC_VERIFICATION = "0X77J6-cDQak8VJkyt1PGegqMjZwEI2HWAYjkwl3OF0"  # Search Console所有権確認トークン
# ---- ツナカレ接続導線（部活メディア→ツナカレ 接続設計 2026-08 D1〜D5準拠） ----
UTM_TAIL = "utm_source=soccermania&utm_medium=referral&utm_campaign="
TUNAKARE_SPONSOR_SEARCH_URL = f"https://tunakare.jp/?{UTM_TAIL}sponsor"
TUNAKARE_LISTING_URL = f"https://lp.tunakare.jp/s01/?{UTM_TAIL}listing"
TUNAKARE_MEDIA_PR_URL = f"https://media.tunakare.jp/contact/student/?{UTM_TAIL}media-pr"
TUNAKARE_SHUKATSU_URL = f"https://shukatsu.tunakare.jp/?{UTM_TAIL}shukatsu"
TUNAKARE_CAREER_URL = f"https://career.tunakare.jp/?{UTM_TAIL}career"
TUNAKARE_BIZ_GUIDE_URL = f"https://career.tunakare.jp/biz/guide?{UTM_TAIL}biz-guide"

# ---- 学生向け主導線: 競技名入りガクチカ資料DL（2026-09-09 決定） ----
SPORT_NAME = "サッカー"
GAKUCHIKA_URL = f"https://shukatsu.tunakare.jp/download/gakuchika-template?{UTM_TAIL}gakuchika-template"
GAKUCHIKA_TEXT = f"{SPORT_NAME}部のガクチカ、書き方テンプレ＆例文集（無料PDF）を受け取る"
GAKUCHIKA_DATA_URL = f"https://shukatsu.tunakare.jp/download/gakuchika-template?{UTM_TAIL}gakuchika-data"  # データページの学生向け帯

SHUKATSU_BAND_URL = "https://shukatsu.tunakare.jp/register?utm_source=soccermania&utm_medium=cta&utm_campaign=shukatsu_band"  # 就活相談の登録（記事末尾・チームページ末尾の帯）
# 順位表ページの「目的別の入口」（2026-12-04）。リンク先は既存の就活相談の帯・協賛の行と同じで utm_campaign だけ変える
SHUKATSU_ENTRY_URL = SHUKATSU_BAND_URL.replace("utm_campaign=shukatsu_band", "utm_campaign=standings_entry")
SPONSOR_ENTRY_URL = TUNAKARE_SPONSOR_SEARCH_URL.replace("utm_campaign=sponsor", "utm_campaign=standings_entry")

# ---- お問い合わせ（中立リレーAPI経由・運営元秘匿。メディアSNS統合要件定義_2026-08 §3-1）
CONTACT_MEDIA_KEY = "soccer"
CONTACT_RELAY_URL = "https://mania-contact.vercel.app/api/contact"

ARTICLE_CTA_BANDS = {
    # cta値: (見出し, リンク文言, 遷移先, GA4イベント名)
    "shukatsu": (f"{SPORT_NAME}部の「ガクチカ」、書き方で迷っていませんか？",
                 f"{GAKUCHIKA_TEXT} →", GAKUCHIKA_URL, "cv_gakuchika_click"),
    "career": ("体育会出身の転職・キャリア相談はこちら。", "career.tunakareで相談する →", TUNAKARE_CAREER_URL, "cv_career_click"),
    "listing": ("遠征費・運営資金に。協賛募集を無料で掲載できます。", "無料で掲載する →", TUNAKARE_LISTING_URL, "cv_listing_click"),
    "sponsor": ("この部活・競技を応援したい方へ。", "ツナカレで協賛募集中の部活を探す →", TUNAKARE_SPONSOR_SEARCH_URL, "cv_sponsor_click"),
}
# 記事末の帯の計測位置（position）は cta_band_<種類>。種類は帯が案内する先（shukatsu の記事はガクチカ資料）。
# 副帯（取材募集）は cta_band_media。チームページの応援ブロックは sponsor_block_<種類>（sponsor / gakuchika / shukatsu / guide / listing / media）。
CTA_BAND_KINDS = {"shukatsu": "gakuchika", "career": "career", "listing": "listing", "sponsor": "sponsor"}
# 部員が読む分類（frontmatter の category）。cta: sponsor の記事は、応援者向けの帯の代わりにガクチカ資料の帯を出す。
# 観戦・結果・順位・大会・進路・ルール解説など、読者が部員とは限らない分類は含めない。
PLAYER_CATEGORIES = {"技術・戦術", "部員向けガイド", "部員向け", "コンディション", "コンディショニング", "道具の選び方"}
# sponsor記事末帯の副帯（学生向け就活相談 → 取材募集に置き換え。2026-09-09 決定）
ARTICLE_CTA_SPONSOR_SUB = ("取材してほしい部活を募集中", "取材に応募する →", TUNAKARE_MEDIA_PR_URL, "cv_media_pr_click")

WEEKDAYS_JP = ["月", "火", "水", "木", "金", "土", "日"]
LEAGUE_ORDER = [
    "kanto-1-2026", "kanto-2-2026",
    "kansai-1-2026", "kansai-2-2026",
    "tohoku-1-2026", "tohoku-2-2026",
    "hokushinetsu-1-2026", "hokushinetsu-2-2026",
]
REGION_ORDER = ["関東", "関西", "東北", "北信越"]
RECORDS_MIN_PLAYED = 30  # 記録室を生成する最低試合数（データが薄いリーグは非表示）

_sitemap_paths: list[str] = []


# ---------------------------------------------------------------- data loading

def load_leagues():
    leagues = []
    for code in LEAGUE_ORDER:
        d = DATA / "leagues" / code
        if not (d / "matches.json").exists():
            continue
        lg = {
            "code": code,
            "matches": json.loads((d / "matches.json").read_text(encoding="utf-8")),
            "standings": json.loads((d / "standings.json").read_text(encoding="utf-8")),
            "teams": json.loads((d / "teams.json").read_text(encoding="utf-8")),
            "meta": json.loads((d / "meta.json").read_text(encoding="utf-8")),
            "hist": [],
        }
        hdir = d / "history"
        if hdir.exists():
            lg["hist"] = [json.loads(f.read_text(encoding="utf-8"))
                          for f in sorted(hdir.glob("*.json"), reverse=True)]
        lg["matches_by_year"] = ([(lg["meta"]["season_year"], lg["matches"])]
                                 + [(h["year"], h["matches"]) for h in lg["hist"]])
        lg["played_total"] = sum(1 for _, ms in lg["matches_by_year"]
                                 for m in ms if m["status"] == "played")
        lg["has_records"] = lg["played_total"] >= RECORDS_MIN_PLAYED
        lg["label"] = lg["meta"]["league"]
        leagues.append(lg)
    return leagues


def load_articles():
    if not CONTENT.exists():
        return []
    arts = []
    for f in sorted(CONTENT.glob("*.md")):
        raw = f.read_text(encoding="utf-8")
        _, fm, body = raw.split("---", 2)
        a = {"slug": f.stem, "body": body.strip()}
        for line in fm.strip().splitlines():
            k, _, v = line.partition(":")
            a[k.strip()] = v.strip()
        arts.append(a)
    arts.sort(key=lambda a: (a.get("date", ""), a["slug"]), reverse=True)
    return arts


# ---------------------------------------------------------------- text helpers

def date_jp(iso, with_year=False):
    d = date.fromisoformat(iso)
    wd = WEEKDAYS_JP[d.weekday()]
    return (f"{d.year}年" if with_year else "") + f"{d.month}月{d.day}日（{wd}）"


def score_str(m):
    return f'{m["home_score"]} - {m["away_score"]}' if m["status"] == "played" else "—"


def club_label(team):
    return f"{team}サッカー部"


def match_headline(m):
    if m["status"] != "played":
        d = f'（{date_jp(m["date"])}）' if m["date"] else ""
        return f'【{m["category"]}】{m["home"]} vs {m["away"]}{d}'
    hs, as_ = m["home_score"], m["away_score"]
    if hs == as_:
        return f'【{m["category"]}】{m["home"]} {hs}-{as_} {m["away"]} 引き分け'
    winner = m["home"] if hs > as_ else m["away"]
    return f'【{m["category"]}】{winner} 勝利　{m["home"]} {hs}-{as_} {m["away"]}'


def match_report(m, standings, league_name):
    d = date_jp(m["date"], with_year=True) if m["date"] else "日程未定"
    if m["status"] != "played":
        t = f'、{m["time"]}キックオフ予定' if m["time"] != "未定" else ""
        return (f'{d}、{m["venue"]}にて{league_name}の'
                f'{m["home"]}対{m["away"]}が行われる予定です{t}。')
    hs, as_ = m["home_score"], m["away_score"]
    base = (f'{d}、{m["venue"]}にて{league_name}の'
            f'{m["home"]}対{m["away"]}が行われました。')
    if hs == as_:
        result = f'試合は両者譲らず{hs}-{as_}の引き分けに終わりました。'
    else:
        winner = m["home"] if hs > as_ else m["away"]
        loser = m["away"] if hs > as_ else m["home"]
        result = f'試合は{winner}が{max(hs, as_)}-{min(hs, as_)}で{loser}を下しました。'
    ctx = ""
    for e in standings.get(m["category"], []):
        if hs != as_ and e["team"] == (m["home"] if hs > as_ else m["away"]):
            ctx = f'この結果、{e["team"]}は{league_name}で{e["rank"]}位（勝ち点{e["points"]}）につけています。'
    return base + result + ctx


def h2h_list(a, b, matches_by_year):
    out = []
    for year, ms in matches_by_year:
        for m in ms:
            if m["status"] == "played" and {m["home"], m["away"]} == {a, b}:
                out.append((year, m))
    out.sort(key=lambda ym: ym[1]["date"] or "", reverse=True)
    return out


def newest_first(ms):
    """試合を日付の新しい順に並べる（同日は元の並びのまま。日付なしは末尾）。"""
    return sorted(ms, key=lambda m: m["date"] or "", reverse=True)


def recent_results(team, matches, n=3):
    # 不戦勝（棄権）等で日程未定のまま結果だけ確定している試合はここでは除外する
    # （date_jp を呼ぶ表示箇所のため日付必須）。
    ms = [m for m in matches
          if m["status"] == "played" and m["date"] and team in (m["home"], m["away"])]
    return newest_first(ms)[:n]


def result_mark(m, team):
    gf = m["home_score"] if m["home"] == team else m["away_score"]
    ga = m["away_score"] if m["home"] == team else m["home_score"]
    return "○" if gf > ga else ("△" if gf == ga else "●")


def badge(mark):
    cls = {"○": "w", "△": "d", "●": "l"}[mark]
    return f'<span class="mk mk-{cls}">{mark}</span>'


def jsonld_sports_event(m, league_name):
    data = {
        "@context": "https://schema.org",
        "@type": "SportsEvent",
        "name": f'{league_name} {m["home"]} vs {m["away"]}',
        "location": {"@type": "Place", "name": m["venue"]},
        "homeTeam": {"@type": "SportsTeam", "name": club_label(m["home"])},
        "awayTeam": {"@type": "SportsTeam", "name": club_label(m["away"])},
        "sport": "Soccer",
    }
    if m["date"]:
        data["startDate"] = m["date"]
    return ('<script type="application/ld+json">'
            + json.dumps(data, ensure_ascii=False) + "</script>")


# ---------------------------------------------------------------- markdown

def md_inline(s):
    s = escape(s, quote=False)
    s = s.replace("&lt;!-- index-lane-link --&gt;", "<!-- index-lane-link -->")
    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    return s


DIAGRAM_RE = re.compile(r"^!\[([^\]]*)\]\(diagram:([a-z0-9][a-z0-9-]*)\)$")


def svg_size(slug, article=""):
    """assets/diagrams/<slug>.svg の viewBox から (幅, 高さ) を返す。無ければビルド失敗。"""
    f = DIAGRAMS / f"{slug}.svg"
    if not f.exists():
        raise ValueError(f"図 diagram:{slug} が見つかりません（{f}）記事: {article or '(不明)'}")
    head = f.read_text(encoding="utf-8")[:2000]
    m = re.search(r'viewBox\s*=\s*"\s*[-\d.]+[\s,]+[-\d.]+[\s,]+([\d.]+)[\s,]+([\d.]+)\s*"', head)
    if not m:
        return None
    fmt = lambda v: str(int(float(v))) if float(v) == int(float(v)) else v
    return fmt(m.group(1)), fmt(m.group(2))


def diagram_figure(caption, slug, rel, article=""):
    size = svg_size(slug, article)
    wh = f' width="{size[0]}" height="{size[1]}"' if size else ""
    cap = escape(caption)
    return (f'<figure class="diagram"><img src="{rel}assets/diagrams/{slug}.svg" alt="{cap}" '
            f'loading="lazy"{wh}><figcaption>{cap}</figcaption></figure>')


def load_glossary_terms():
    """data/glossary.json の terms。ファイルが無ければ None（機能オフ）。"""
    if not GLOSSARY_FILE.exists():
        return None
    return json.loads(GLOSSARY_FILE.read_text(encoding="utf-8")).get("terms", [])


_TAG_RE = re.compile(r"<[^>]*>")
_VOID = {"img", "br", "hr", "input", "meta", "link", "wbr"}
_SKIP_ANCESTORS = {"h1", "h2", "h3", "h4", "h5", "h6", "a", "th", "svg", "script", "style", "button"}
_TEXT_ANCESTORS = {"p", "li", "td", "figcaption"}
_KATA = re.compile(r"[ァ-ヺーヽヾ]")  # 中黒「・」や「゠」は区切りなので含めない
_ALNUM = re.compile(r"[A-Za-z0-9]")


def _edge_ok(text, start, end):
    """カタカナ/英数字の語は、前後が同種の文字なら別の語の一部とみなしてマッチさせない。"""
    first, last = text[start], text[end - 1]
    prev = text[start - 1] if start > 0 else ""
    nxt = text[end] if end < len(text) else ""
    for ch, nb in ((first, prev), (last, nxt)):
        if not nb:
            continue
        if _KATA.match(ch) and _KATA.match(nb):
            return False
        if _ALNUM.match(ch) and _ALNUM.match(nb):
            return False
    return True


def _term_span(t, article="", link=False):
    tip = escape(t["short"], quote=False)
    img = ""
    if t.get("diagram"):
        size = svg_size(t["diagram"], article or f'glossary:{t["id"]}')
        wh = f' width="{size[0]}" height="{size[1]}"' if size else ""
        img = (f'<img src="{{rel}}assets/diagrams/{t["diagram"]}.svg" alt="" loading="lazy"{wh}>')
    more = (f'<a class="term-more" href="{{rel}}glossary/#term-{escape(t["id"])}">用語辞典で見る</a>'
            if link else "")
    return (f'<span class="term" tabindex="0" role="button" aria-expanded="false" data-term="{escape(t["id"])}">'
            f'{{text}}<span class="term-tip" role="tooltip">{tip}{img}{more}</span></span>')


def apply_glossary(html, terms, rel="", max_terms=GLOSSARY_MAX_PER_ARTICLE, article="", glossary_link=False):
    """本文HTML中、各用語の最初の出現1か所だけを .term で包む。"""
    if not terms:
        return html
    by_form = {}
    for t in terms:
        for form in [t["term"], *t.get("aliases", [])]:
            by_form.setdefault(escape(form, quote=False), t)
    forms = sorted(by_form, key=len, reverse=True)
    pat = re.compile("|".join(re.escape(f) for f in forms))
    used, stack, out, pos = set(), [], [], 0

    def convert(text):
        res, last = [], 0
        for m in pat.finditer(text):
            t = by_form[m.group(0)]
            if t["id"] in used or len(used) >= max_terms or not _edge_ok(text, m.start(), m.end()):
                continue
            used.add(t["id"])
            span = _term_span(t, article, glossary_link).replace("{rel}", rel)
            res.append(text[last:m.start()])
            res.append(span.replace("{text}", m.group(0)))
            last = m.end()
        res.append(text[last:])
        return "".join(res)

    for m in _TAG_RE.finditer(html):
        text = html[pos:m.start()]
        if text:
            ok = any(x in _TEXT_ANCESTORS for x in stack) and not any(x in _SKIP_ANCESTORS for x in stack)
            out.append(convert(text) if ok else text)
        tag = m.group(0)
        out.append(tag)
        pos = m.end()
        tm = re.match(r"<(/?)([A-Za-z][A-Za-z0-9]*)", tag)
        if tm:
            name = tm.group(2).lower()
            if tm.group(1):
                if name in stack:
                    while stack and stack.pop() != name:
                        pass
            elif name not in _VOID and not tag.endswith("/>"):
                stack.append(name)
    out.append(html[pos:])
    return "".join(out)


def md_to_html(md, rel="", article=""):
    out, para = [], []
    in_ul = in_ol = in_table = False

    def close_blocks():
        nonlocal in_ul, in_ol, in_table
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False
        if in_table:
            out.append("</tbody></table></div>")
            in_table = False

    def flush_para():
        nonlocal para
        if para:
            out.append("<p>" + md_inline(" ".join(para)) + "</p>")
            para = []

    for line in md.splitlines():
        s = line.strip()
        dm = DIAGRAM_RE.match(s)
        if dm:
            flush_para(); close_blocks()
            out.append(diagram_figure(dm.group(1), dm.group(2), rel, article))
            continue
        if s.startswith("|") and s.endswith("|") and len(s) > 1:
            flush_para()
            if in_ul or in_ol:
                close_blocks()
            cells = [c.strip() for c in s.strip("|").split("|")]
            if all(re.fullmatch(r"[-: ]+", c) for c in cells):
                continue
            if not in_table:
                out.append('<div class="tbl"><table><thead><tr>'
                           + "".join(f"<th>{md_inline(c)}</th>" for c in cells)
                           + "</tr></thead><tbody>")
                in_table = True
            else:
                out.append("<tr>" + "".join(f"<td>{md_inline(c)}</td>" for c in cells) + "</tr>")
            continue
        if in_table:
            out.append("</tbody></table></div>")
            in_table = False
        if not s:
            flush_para()
            close_blocks()
        elif s.startswith("### "):
            flush_para(); close_blocks()
            out.append(f"<h3>{md_inline(s[4:])}</h3>")
        elif s.startswith("## "):
            flush_para(); close_blocks()
            out.append(f"<h2>{md_inline(s[3:])}</h2>")
        elif s.startswith("- "):
            flush_para()
            if not in_ul:
                close_blocks()
                out.append("<ul>")
                in_ul = True
            out.append(f"<li>{md_inline(s[2:])}</li>")
        elif re.match(r"^\d+\.\s", s):
            flush_para()
            if not in_ol:
                close_blocks()
                out.append("<ol>")
                in_ol = True
            item = re.sub(r"^\d+\.\s", "", s)
            out.append(f"<li>{md_inline(item)}</li>")
        else:
            para.append(s)
    flush_para()
    close_blocks()
    return "\n".join(out)


# ---------------------------------------------------------------- page shell

def _gtag_onclick(event, position, **extra):
    """クリック計測の onclick 属性。設置場所(position)とページ種別(body の data-page-type)を付ける。"""
    params = "".join(f"{k}:'{v}'," for k, v in extra.items())
    return (f'onclick="window.gtag&&gtag(\'event\',\'{event}\',{{{params}position:\'{position}\','
            'page_type:document.body.dataset.pageType})"')


def contact_feature_cta(rel):
    """チーム・大学ページ向け: 部の紹介記事（無料）の依頼導線。location=team-feature で計測。"""
    return ('<p class="contact-cta">この部の関係者の方へ：部の紹介記事を無料で作成します。'
            f'<a href="{rel}contact/index.html?type=feature" data-cta="contact_click" data-cta-location="team-feature" '
            + _gtag_onclick("contact_click", "contact_team-feature", location="team-feature") + '>依頼する →</a></p>')


def contact_cta(rel, location):
    """データページ末尾の問い合わせ案内（自サイト内リンクのためPR表記なし）。
    location: standings|schedule|match|team|result。クリックはGA4 contact_clickで計測。"""
    return ('<p class="contact-cta">掲載内容の誤りや、試合・チームに関する情報提供は編集部までお知らせください。'
            f'<a href="{rel}contact/index.html" data-cta="contact_click" data-cta-location="{location}" '
            + _gtag_onclick("contact_click", f"contact_{location}", location=location) + '>編集部に連絡する →</a></p>')


NAV_ITEMS = [
    ("index.html", "トップ"),
    ("contact/index.html", "お問い合わせ"),
]

# ---------------------------------------------------------------- 全国大会（組み合わせ・日程・結果）
# data/tournaments/<id>.json があれば /<id>/ にページを作り、ナビ・トップ・リーグトップから案内する。
TOURNAMENTS = [
    {"id": "incare-2026", "nav": "インカレ2026", "guide": "incare-2026-schedule-guide",
     "title": "全日本大学サッカー選手権大会（インカレ）2026 組み合わせ・日程・結果・出場校",
     "related": ["インカレ", "全国"],
     "others": [("incare-women-2026", "女子の大会は", "全日本大学女子サッカー選手権大会（インカレ女子）の組み合わせ・日程・結果", "をご覧ください。")]},
    # nav が無い大会はグローバルナビ・トップの案内に出さない。team_links が偽の大会は、校名に男子のチームページへのリンクを付けない
    # （女子の校名が、同名の男子チームのページにつながるのを防ぐ）
    {"id": "incare-women-2026", "nav": None, "guide": "daigaku-soccer-joshi-bu-shinro-erabikata",
     "title": "全日本大学女子サッカー選手権大会（インカレ女子）2026 組み合わせ・日程・結果・出場校",
     "team_links": False, "related": ["女子", "インカレ"],
     "others": [("incare-2026", "男子の大会は", "全日本大学サッカー選手権大会（インカレ）の組み合わせ・日程・結果", "をご覧ください。")]},
]
_tournaments = []   # 読み込めた大会（main() で設定）。要素: {"conf":..., "data":...}
_standings_leagues = []   # 順位表ページを持つリーグ（main() で設定）。ほかのリーグの順位表の一覧に使う
_team_pages = {}    # チーム名（正規化）→ チームページの相対パス（<リーグ>/clubs/<slug>/）


def _team_key(name):
    """「新潟医療福祉大学」と「新潟医療福祉大」のような表記の違いを同じ学校として扱う。"""
    return re.sub(r"大学$", "大", name.strip())


def load_tournaments(leagues):
    _tournaments.clear()
    _team_pages.clear()
    for lg in leagues:   # LEAGUE_ORDER 順（1部が先）。同じ学校は最初のリーグのページ
        for t in lg["teams"].values():
            _team_pages.setdefault(_team_key(t["team"]), f'{lg["code"]}/clubs/{t["slug"]}/index.html')
    for conf in TOURNAMENTS:
        base = DATA / "tournaments"
        data = tournament.load(base / f'{conf["id"]}.json', base / f'{conf["id"]}-overrides.json')
        if data:
            _tournaments.append({"conf": conf, "data": data})
    for t in _tournaments:
        if t["conf"].get("nav"):
            NAV_ITEMS.insert(-1, (f'{t["conf"]["id"]}/index.html', t["conf"]["nav"]))


TOURNAMENT_LISTED_DAYS = 14   # 順位表ページの案内は、大会の最終日からこの日数を過ぎたら出さない


def _tournament_listed(t, today):
    """大会の最終日から TOURNAMENT_LISTED_DAYS 日以内か（最終日が分からなければ出す）。"""
    final = tournament._final(t["data"])
    if not final or not final.get("date"):
        return True
    return (date.fromisoformat(today) - date.fromisoformat(final["date"])).days <= TOURNAMENT_LISTED_DAYS


def tournament_note(R, code=None, *, page=None, today=None, position=None):
    """トップ・リーグトップから全国大会ページへの案内。一部のリーグトップ（related.holdout() の対象）には出さない。
    page を渡すと、リーグトップの代わりにそのページ（例 "/kansai-1-2026/standings/"）が比較中かを見て、
    大会の最終日から14日たった大会は出さない（順位表ページ用。today は 'YYYY-MM-DD'）。position を渡すとリンクに data-position を付ける。"""
    if page:
        if standings_nav.in_holdout(page, related.holdout()):
            return ""
    elif code and f"/{code}/" in related.holdout():
        return ""
    items = [t for t in _tournaments if t["conf"].get("nav")]
    if page:
        items = [t for t in items if _tournament_listed(t, today or related.today_jst().isoformat())]
    if not items:
        return ""
    pos = f' data-position="{position}"' if position else ""
    links = "、".join(f'<a href="{R}{t["conf"]["id"]}/index.html"{pos}>{escape(t["conf"]["nav"])}の組み合わせ・日程・結果</a>'
                      for t in items)
    return f'<p class="note">全国大会の最新情報は{links}で確認できます。</p>'


def build_tournaments(articles, meta):
    R = "../"
    for t in _tournaments:
        conf, data = t["conf"], t["data"]
        now = datetime.now(tournament.JST)
        canonical = f'{SITE_BASE}{conf["id"]}/'

        def link(name):
            if not conf.get("team_links", True):
                return None
            key = _team_key(name)
            return R + _team_pages[key] if key in _team_pages else None

        final = tournament._final(data)
        fin_txt = ""
        if final and final.get("date"):
            fin_txt = (f'決勝は{tournament.date_jp(final["date"])}{final.get("time") or ""}'
                       + (f'、会場は{final["venue"]}' if final.get("venue") else "") + "。")
        desc = (f'{data["nickname"]}（{data["name"]}）{data["year"]}の組み合わせ・日程・結果・出場校{len(data.get("entrants", []))}校を、'
                f'公式サイトで確かめた内容で更新。{fin_txt}')
        guide = next((a for a in articles if a["slug"] == conf["guide"]), None)
        body = (f'<p class="breadcrumb"><a href="{R}index.html">トップ</a> › {escape(data["nickname"])}{data["year"]}</p>')
        body += (f'<h1>{escape(data["edition"])}{escape(data["name"])}（{escape(data["nickname"])}）'
                 f'{data["year"]}年度 組み合わせ・日程・結果</h1>')
        body += (f'<p class="lead">{escape(data["full_name"])}。公式サイトで確かめた内容を、'
                 f'{escape(tournament.as_of_jp(data["as_of"]))}時点で掲載しています。</p>')
        sections = tournament.render_sections(data, now, link if conf.get("team_links", True) else None)
        if not conf.get("team_links", True):   # チームページへのリンクが無い大会では、リンクの案内文を外す
            sections = sections.replace("当サイトにチームページがある学校はリンクしています。", "")
        body += sections
        body += gakuchika_data_band("tournament")
        if guide:
            body += (f'<p class="note">大会方式・出場枠・歴代の決勝の結果は'
                     f'<a href="{R}articles/{guide["slug"]}/index.html">{escape(guide["title"])}</a>にまとめています。</p>')
        for other_id, before, text, after in conf.get("others", []):
            if any(o["conf"]["id"] == other_id for o in _tournaments):
                body += (f'<p class="note">{escape(before)}<a href="{R}{other_id}/index.html">{escape(text)}</a>'
                         f'{escape(after)}</p>')
        body += tournament_related(conf.get("related", ["インカレ", "全国"]), articles, R, body)
        body += tournament.sources_html(data)
        body += contact_cta(R, "tournament")
        tmeta = dict(meta, sources=data["sources"], fetched_at=data["as_of"])
        write_page(conf["id"],
                   page(R, f'{conf["title"]} | サッカーマニア', body, tmeta, path=f'{conf["id"]}/', desc=desc,
                        extra_head=tournament.jsonld(data, SITE_BASE, canonical, team_label=club_label) + "\n",
                        page_type="tournament"))


def league_subnav(lg, L):
    items = [("index.html", "リーグトップ"), ("schedule/index.html", "日程・結果"),
             ("standings/index.html", "順位表"), ("teams/index.html", "チーム")]
    if lg["has_records"]:
        items.append(("records/index.html", "記録室"))
    links = "".join(f'<a href="{L}{href}">{label}</a>' for href, label in items)
    return ('<div class="league-nav"><div class="league-nav-inner">'
            f'<span class="league-name">{escape(lg["label"])}</span>{links}</div></div>')


def page(rel, title, body, meta, *, path="", desc="", extra_head="", og_type="website",
         subnav="", sitemap=True, sticky="", page_type="other"):
    if sitemap:
        _sitemap_paths.append(path)
    else:
        extra_head = '<meta name="robots" content="noindex, nofollow">\n' + extra_head
    desc = desc or "大学サッカーの試合結果・日程・順位表・チーム戦績を毎日更新する情報メディア。"
    url = SITE_BASE + path
    og_image = ""
    if (ASSETS / "ogp.png").exists():
        og_image = (f'<meta property="og:image" content="{SITE_BASE}assets/ogp.png">\n'
                    '<meta name="twitter:card" content="summary_large_image">\n')
    ga = ""
    if GA_MEASUREMENT_ID:
        ga = (f'<script async src="https://www.googletagmanager.com/gtag/js?id={GA_MEASUREMENT_ID}"></script>'
              '<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}'
              f"gtag('js',new Date());gtag('config','{GA_MEASUREMENT_ID}');</script>")
    gsc = (f'<meta name="google-site-verification" content="{GSC_VERIFICATION}">\n'
           if GSC_VERIFICATION else "")
    nav = "".join(f'<a href="{rel}{href}">{label}</a>' for href, label in NAV_ITEMS)
    body_class = ' class="has-sticky-cta"' if sticky else ""
    body_class += f' data-page-type="{page_type}"'
    if "sources" in meta:
        src_html = " / ".join(
            f'<a href="{escape(s["url"])}">{escape(s["label"])}</a>' for s in meta["sources"])
    else:
        src_html = f'<a href="{escape(meta["source_url"])}">{escape(meta["source"])}</a>'
    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{gsc}<title>{escape(title)}</title>
<meta name="description" content="{escape(desc)}">
<meta property="og:title" content="{escape(title)}">
<meta property="og:description" content="{escape(desc)}">
<meta property="og:type" content="{og_type}">
<meta property="og:url" content="{escape(url)}">
<meta property="og:site_name" content="サッカーマニア">
{og_image}<link rel="icon" href="{rel}assets/favicon.svg" type="image/svg+xml">
<link rel="canonical" href="{escape(url)}">
{extra_head}{ga}
<link rel="stylesheet" href="{rel}style.css">
</head>
<body{body_class}>
<header class="site-header">
  <div class="header-inner">
    <a class="brand" href="{rel}index.html"><span class="brand-tick"></span>サッカーマニア<span class="brand-sub">JAPAN COLLEGE SOCCER</span></a>
    <nav class="global-nav">{nav}</nav>
  </div>
</header>
{subnav}
<main>
{body}
</main>
<footer class="site-footer">
  <div class="footer-inner">
    <p class="footer-brand">サッカーマニア</p>
    <nav class="footer-nav">{nav}</nav>
    <p>試合データ出典: {src_html}
    （情報更新日: {escape(meta['fetched_at'][:10])}）</p>
    <p>サッカーマニアは大学サッカーの情報メディアです。掲載の順位・成績の集計値は編集部の集計によるものです。確定情報は各連盟・協会公式の発表をご確認ください。</p>
    <p>運営：株式会社PieceTimes</p>
  </div>
</footer>
{sticky}
{CTA_VIEW_SCRIPT}
{standings_nav.NAV_CLICK_SCRIPT}
</body>
</html>"""


def write_page(path, html):
    out = SITE / path / "index.html" if path else SITE / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")


# ---------------------------------------------------------------- components

def pr_link(url, text, event, cta_class="cta", position=None, observe=True):
    """ツナカレ系の外部リンク共通レンダラー。全リンクに rel="noopener sponsored" と
    「PR」ラベルを付与する（部活メディア→ツナカレ接続設計 D5）。

    position を渡すと data-cta / data-position 属性を付与し、page() 側の共通スクリプトが
    IntersectionObserver で表示計測（GA4 cta_view）できるようにする（CTA計測 2026-09-09 決定）。
    position はクリック計測の設置場所にも使う。observe=False は表示計測の対象にしない（クリック計測のみ）。
    """
    attrs = f' data-cta="{event}" data-position="{position}"' if (position and observe) else ""
    return (f'<a class="{cta_class}"{attrs} href="{escape(url)}" target="_blank" rel="noopener sponsored" '
            + _gtag_onclick(event, position or "link") + '>'
            f'<span class="pr-badge">PR</span>{escape(text)}</a>')


SPONSOR_ROW_LABEL = "ツナカレで協賛募集中の部活を探す"


def sponsor_block():
    """チームページの応援ブロック（D2改訂版→2026-09-09 改訂）。全チーム共通の汎用導線を表示する。

    個別部活への協賛ページ直リンク・団体名表示は行わない（募集中の部活はツナカレに
    遷移して初めてわかる設計。案件には締切・停止があり静的サイト側に募集状況を持つと
    管理不能になるため）。

    学生向け主導線は競技名入りガクチカ資料DL（塗り/通常cta）とし、既存の就活相談は
    副導線（outline/cta-sub）として残す。企業向け資料DL・協賛・掲載・取材の導線は現状維持。
    """
    parts = ['<section class="sponsor"><h2>この部活を応援する</h2>']
    parts.append(f'<p>{pr_link(TUNAKARE_SPONSOR_SEARCH_URL, f"この部活・競技を応援したい方へ: {SPONSOR_ROW_LABEL}", "cv_sponsor_click", position="sponsor_block_sponsor")}</p>')
    parts.append(f'<p>{pr_link(GAKUCHIKA_URL, f"この部の学生の方へ: {GAKUCHIKA_TEXT}", "cv_gakuchika_click", position="sponsor_block_gakuchika")}</p>')
    parts.append(f'<p>{pr_link(TUNAKARE_SHUKATSU_URL, "部活と両立できる就活相談もあります（無料・メールで回答）", "cv_shukatsu_click", "cta cta-sub", position="sponsor_block_shukatsu")}</p>')
    parts.append(f'<p>{pr_link(TUNAKARE_BIZ_GUIDE_URL, "体育会学生の採用を検討中の企業の方へ: 体育会学生採用ガイド2026（無料資料）", "cv_guide_click", "cta cta-sub", position="sponsor_block_guide")}</p>')
    parts.append(f'<p>{pr_link(TUNAKARE_LISTING_URL, "この部の関係者の方へ: 協賛募集を無料で掲載", "cv_listing_click", "cta cta-sub", position="sponsor_block_listing")}</p>')
    parts.append(f'<p>{pr_link(TUNAKARE_MEDIA_PR_URL, "取材してほしい部活を募集中", "cv_media_pr_click", "cta cta-sub", position="sponsor_block_media")}</p>')
    parts.append('</section>')
    return "".join(parts)


def article_cta_band(cta, category="", body=""):
    """記事frontmatterのcta値に応じたCTA帯（D3→2026-09-09 改訂）。noneまたは未対応値は帯なし。

    cta: shukatsu の記事は主帯を競技名入りガクチカ資料DLに置き換える。
    cta: sponsor の記事は読者の大半が学生・保護者・OBのため、sponsor帯の直後に
    「取材してほしい部活を募集中」の副帯（outlineスタイル）を必ず追加する
    （旧・学生向け就活相談の副帯は廃止）。
    cta: sponsor でも、category が PLAYER_CATEGORIES（部員が読む分類）の記事は主帯をガクチカ資料にする
    （position=cta_band_gakuchika_player。副帯は変えない）。
    """
    info = ARTICLE_CTA_BANDS.get(cta)
    if not info:
        return ""
    position = "cta_band_" + CTA_BAND_KINDS[cta]
    if cta == "sponsor" and category in PLAYER_CATEGORIES and GAKUCHIKA_URL not in body:
        # 部員が読む記事は、主帯を応援者向けからガクチカ資料に切り替える（本文にガクチカ資料の案内が既にある記事は重ねない）
        info, position = ARTICLE_CTA_BANDS["shukatsu"], "cta_band_gakuchika_player"
    headline, label, url, event = info
    band = (f'<section class="cta-band"><p class="cta-band-head">{escape(headline)}</p>'
            f'<p>{pr_link(url, label, event, position=position)}</p></section>')
    if cta == "sponsor":
        s_headline, s_label, s_url, s_event = ARTICLE_CTA_SPONSOR_SUB
        band += (f'<section class="cta-band cta-band-sub"><p class="cta-band-head">{escape(s_headline)}</p>'
                 f'<p>{pr_link(s_url, s_label, s_event, "cta cta-sub", position="cta_band_media")}</p></section>')
    return band


SHUKATSU_BAND_SUB = "体育会の学生のための就活相談です。45分のオンラインで、無料で相談できます。"
SHUKATSU_BAND_LABEL = "無料で就活相談を始める"


def shukatsu_cta_band(position="shukatsu_cta_band"):
    """記事末尾・チームページ末尾に出す、就活相談の登録への導線CTA帯（紺地・白文字）。
    記事ではarticle CTAの直後に常時1つ、チームページでは既存CTA群の後に1つ置く。
    2026-11-15決定: 記事末尾とチームページ末尾の帯は就活相談の登録
    """
    heading = "部活を続けながら、就活も進めたい方へ"
    sub = SHUKATSU_BAND_SUB
    return (f'<section class="shukatsu-cta-band" data-cta="cv_shukatsu_click" data-position="{position}">'
            '<span class="pr-tag-light">PR</span>'
            f'<p class="shukatsu-cta-band-text"><strong>{escape(heading)}</strong><br>{escape(sub)}</p>'
            f'<a class="cta" href="{escape(SHUKATSU_BAND_URL)}" rel="noopener" '
            + _gtag_onclick("cv_shukatsu_click", position) + f'>{SHUKATSU_BAND_LABEL} →</a></section>')


SHUKATSU_BANNER_URL_TMPL = "https://shukatsu.tunakare.jp/register?utm_source=soccermania&utm_medium=banner&utm_campaign=shukatsu_banner_{kind}"
SHUKATSU_BANNER_ALT = {
    "player": "PR ツナカレ就活　サッカー部の学生へ　部活も、就活も、あきらめない。　45分・オンライン・日時を選んで予約　無料で就活相談する",
    "career": "PR ツナカレ就活　就活が気になりはじめた大学生へ　ガクチカも自己PRも、無料で相談。　45分・オンライン・日時を選んで予約　無料で就活相談する",
    "manage": "PR ツナカレ就活　主務・幹部・マネージャーの学生へ　運営した経験を、ガクチカに。　45分・オンライン・日時を選んで予約　無料で就活相談する",
    "general": "PR ツナカレ就活　サッカーが好きな大学生へ　部活に入っていなくても大丈夫。　45分・オンライン・日時を選んで予約　無料で就活相談する",
}

BANNER_CAREER_WORDS = ("就活", "キャリア", "引退")
BANNER_MANAGE_WORDS = ("運営", "資金調達", "マネージャー", "マネジメント", "スタッフ", "新歓")
BANNER_PLAYER_WORDS = ("技術", "怪我", "ポジション", "トレーニング", "栄養", "道具", "用具", "練習", "戦術",
                       "コンディショ", "生活", "メンタル", "基礎スキル", "分析", "部員向け", "体調", "安全",
                       "入部準備", "学生生活", "部活ライフ", "遠征", "合宿")


def banner_kind(category):
    """記事のカテゴリから、記事の終わりに出す就活相談バナーの種類を決める（設計書7章）。
    上から順に見て、どれにも当たらなければ general（結果・記録・観戦・ルール・進路など）。"""
    c = category or ""
    if any(w in c for w in BANNER_CAREER_WORDS):
        return "career"
    if any(w in c for w in BANNER_MANAGE_WORDS):
        return "manage"
    if any(w in c for w in BANNER_PLAYER_WORDS):
        return "player"
    return "general"


def shukatsu_banner(rel, kind):
    """記事末尾の就活相談の画像バナー（PR）。rel はそのページから見たサイトの根元への相対パス。kind は banner_kind() の値。
    チームページの帯は shukatsu_cta_band("shukatsu_cta_band_team") のまま。"""
    pos = f"shukatsu_banner_{kind}"
    return (f'<aside class="shukatsu-banner" data-cta="cv_shukatsu_click" data-position="{pos}" aria-label="PR 就活相談のご案内">'
            f'<a href="{escape(SHUKATSU_BANNER_URL_TMPL.format(kind=kind))}" rel="noopener" '
            + _gtag_onclick("cv_shukatsu_click", pos) + '>'
            f'<picture><source media="(max-width: 600px)" srcset="{rel}assets/shukatsu-banner-{kind}-sp.webp" width="1080" height="720">'
            f'<img src="{rel}assets/shukatsu-banner-{kind}-pc.webp" width="1440" height="360" alt="{escape(SHUKATSU_BANNER_ALT[kind])}" loading="lazy" decoding="async">'
            '</picture></a></aside>')


def gakuchika_data_band(kind):
    """データページ（トップ・リーグトップ・順位表・日程・試合）の学生向け帯。1ページに1つ、主データの直後に置く。
    kind: home / league / standings / schedule / match。クリックは cv_gakuchika_click（position=data_<kind>）。"""
    heading = f"{SPORT_NAME}部の学生の方へ"
    sub = "入力は1分。送信後、その場でダウンロードできます。"
    return (f'<section class="shukatsu-cta-band data-cta-band" data-cta="cv_gakuchika_click" data-position="data_{kind}">'
            '<span class="pr-tag-light">PR</span>'
            f'<p class="shukatsu-cta-band-text"><strong>{escape(heading)}</strong><br>{escape(sub)}</p>'
            f'<a class="cta" href="{escape(GAKUCHIKA_DATA_URL)}" target="_blank" rel="noopener sponsored" '
            + _gtag_onclick("cv_gakuchika_click", f"data_{kind}") + f'>{escape(GAKUCHIKA_TEXT)} →</a></section>')


# ---- 関連記事（pipeline/related.py）のサイト固有設定
# 結果まとめ（日付つき速報記事）: review-<リーグ>-YYYYMMDD、関東は review-<リーグ>-secNN（節ごと）
RELATED_NEWS_RE = r"^review-(?P<key>[a-z]+-\d)-(?:\d{8}|sec\d+)$"
# データページ種別ごとの定番ガイド。(slug, "MM-DD", "MM-DD") は期間内だけ先頭に出す季節もの。
# 存在しないslug・比較中ページ（pipeline/holdout.json）・別地域のガイドは自動で無視される。
RELATED_PINS = {
    "league": ["kanto-university-soccer-league-system", "kansai-university-soccer-league-system",
               "tohoku-university-soccer-league-system", "hokushinetsu-university-soccer-league-system",
               "daigaku-soccer-league-shurui-9chiku", "daigaku-soccer-kansen-houhou-guide"],
    "standings": ["daigaku-soccer-league-nyuukaisen-chiku-hikaku", "kanto-university-soccer-league-system",
                  "kansai-university-soccer-league-system", "tohoku-university-soccer-league-system",
                  "hokushinetsu-university-soccer-league-system", "daigaku-soccer-kanto-league-2026-shokaku-kakutei"],
    "schedule": [("incare-2026-schedule-guide", "11-20", "12-25"), "daigaku-soccer-nenkan-schedule-calendar",
                 "daigaku-soccer-kansen-houhou-guide", "daigaku-soccer-incare-souridaijinhai-guide"],
    "match": ["daigaku-soccer-kansen-houhou-guide", "soccer-offside-rule-wakariyasuku",
              "soccer-rule-kaisei-2026-27-bukatsu-tsutaekata", "daigaku-soccerbu-senjutsu-yougo-ichiran"],
    "team": ["daigaku-soccer-shinro-suisen-selection", "daigaku-soccerbu-gakuchika-jikopr-kakikata",
             "daigaku-soccer-kyougou-daigaku", "daigaku-soccer-daigaku-sentaku-kijun"],
}
related.configure(news_re=RELATED_NEWS_RE, holdout_file=ROOT / "pipeline" / "holdout.json",
                  pins=RELATED_PINS, skip_categories=("結果まとめ",))


def related_scope(lg):
    """リーグのページに出す関連記事の絞り込み条件（別地域の記事を出さない）。"""
    region = lg["meta"]["region"]
    return [(region, [r for r in REGION_ORDER if r != region])]


def related_block(kind, label, articles, R, lg, page_html):
    """データページ末尾の「関連する読みもの」。ページにすでにある記事リンクは重複させない。"""
    news_key = re.sub(r"-\d{4}$", "", lg["code"])
    picks = related.for_data_page(kind, label, articles, 4, news_key=news_key, scope=related_scope(lg),
                                  exclude=related.linked_slugs(page_html))
    if not picks:
        return ""
    cards = "".join(article_card(a, R) for a in picks)
    return ('<section class="related-reads"><h2>関連する読みもの</h2>'
            f'<div class="digest">{cards}</div>'
            f'<p class="more"><a href="{R}articles/index.html">読みもの一覧へ →</a></p></section>')


def tournament_related(label, articles, R, page_html):
    """大会ページ末尾の「関連する読みもの」。リーグに紐づかないので news_key・scope は使わない。"""
    picks = related.for_data_page("match", label, articles, 4, exclude=related.linked_slugs(page_html))
    if not picks:
        return ""
    cards = "".join(article_card(a, R) for a in picks)
    return ('<section class="related-reads"><h2>関連する読みもの</h2>'
            f'<div class="digest">{cards}</div>'
            f'<p class="more"><a href="{R}articles/index.html">読みもの一覧へ →</a></p></section>')


def sticky_bar():
    """スマホ専用の画面下固定バー（768px未満のみCSSで表示。C 2026-09-09 決定）。

    リンク・イベントはAのガクチカ資料DLと同一。閉じた状態はJS側でsessionStorageに保存する。
    """
    return (
        '<div id="sticky-cta" class="sticky-cta" data-cta="cv_gakuchika_click" data-position="sticky">'
        '<span class="pr-badge">PR</span>'
        f'<span class="sticky-cta-text">{escape(SPORT_NAME)}部のガクチカ テンプレ＆例文集（無料PDF）</span>'
        f'<a class="cta sticky-cta-btn" href="{escape(GAKUCHIKA_URL)}" target="_blank" rel="noopener sponsored" '
        + _gtag_onclick("cv_gakuchika_click", "sticky") + '>受け取る</a>'
        '<button type="button" class="sticky-cta-close" id="sticky-cta-close" aria-label="閉じる">×</button>'
        '</div>'
    )


CTA_VIEW_SCRIPT = """<script>
(function () {
  var DISMISS_KEY = 'smStickyCtaDismissed';
  var bar = document.getElementById('sticky-cta');
  if (bar) {
    try {
      if (sessionStorage.getItem(DISMISS_KEY) === '1') { bar.style.display = 'none'; }
    } catch (e) {}
    var closeBtn = document.getElementById('sticky-cta-close');
    if (closeBtn) {
      closeBtn.addEventListener('click', function () {
        bar.style.display = 'none';
        try { sessionStorage.setItem(DISMISS_KEY, '1'); } catch (e) {}
      });
    }
  }
  if ('IntersectionObserver' in window) {
    var seen = new WeakSet();
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting && !seen.has(entry.target)) {
          seen.add(entry.target);
          var el = entry.target;
          window.gtag && gtag('event', 'cta_view', {
            cta: el.dataset.cta,
            position: el.dataset.position || el.dataset.ctaLocation,
            page_type: document.body.dataset.pageType
          });
          io.unobserve(el);
        }
      });
    }, { threshold: 0.5 });
    document.querySelectorAll('[data-cta]').forEach(function (el) { io.observe(el); });
  }
})();
</script>"""


def support_section_html():
    """トップページの支援セクション（D4）。応援する/無料で掲載/取材募集の3カード。"""
    cards = [
        ("応援する", "気になる部活・応援したい部活の協賛募集を探せます。",
         TUNAKARE_SPONSOR_SEARCH_URL, "応援できる部活を探す →", "cv_sponsor_click"),
        ("無料で掲載", "遠征費・運営資金に。部活の協賛募集を無料で掲載できます。",
         TUNAKARE_LISTING_URL, "協賛募集を掲載する →", "cv_listing_click"),
        ("取材募集", "サッカーマニアが取材してほしい部活を募集しています。",
         TUNAKARE_MEDIA_PR_URL, "取材に応募する →", "cv_media_pr_click"),
    ]
    cards_html = "".join(
        f'<div class="support-card"><h3>{escape(title)}</h3><p>{escape(desc)}</p>'
        f'<p>{pr_link(url, label, event, "cta cta-sub", position="support_card", observe=False)}</p></div>'
        for title, desc, url, label, event in cards)
    return (f'<section class="support-section"><h2>部活を応援する・掲載する</h2>'
            f'<div class="support-cards">{cards_html}</div></section>')


def match_row(m, L, league_label=None, league_code=None):
    link = f'{L}matches/{m["id"]}/index.html' if league_code is None else f'{league_code}/matches/{m["id"]}/index.html'
    lg_cell = f'<td><span class="cat">{escape(league_label)}</span></td>' if league_label else ""
    d = date_jp(m["date"]) if m["date"] else "未定"
    return (f'<tr><td>{d}</td>{lg_cell}<td>{escape(m["time"])}</td>'
            f'<td><a href="{link}">{escape(m["home"])} vs {escape(m["away"])}</a></td>'
            f'<td class="score">{score_str(m)}</td>'
            f'<td class="venue">{escape(m["venue"])}</td></tr>')


def match_table(rows, with_league=False):
    lg_th = "<th>リーグ</th>" if with_league else ""
    return (f'<div class="tbl"><table><thead><tr><th>日付</th>{lg_th}<th>時間</th>'
            '<th>対戦</th><th>スコア</th><th>会場</th></tr></thead>'
            f'<tbody>{rows}</tbody></table></div>')


def standings_table(block, entries, L):
    rows = "".join(
        f'<tr><td class="rank">{e["rank"]}</td>'
        f'<td><a href="{L}clubs/{e["slug"]}/index.html">{escape(e["team"])}</a></td>'
        f'<td><strong>{e["points"]}</strong></td><td>{e["games"]}</td>'
        f'<td>{e["wins"]}-{e["draws"]}-{e["losses"]}</td>'
        f'<td>{escape(str(e["goal_diff"]))}</td></tr>'
        for e in entries)
    return ('<div class="tbl"><table><thead><tr><th>順位</th><th>チーム</th><th>勝点</th>'
            '<th>試合</th><th>勝-分-敗</th><th>得失</th></tr></thead>'
            f'<tbody>{rows}</tbody></table></div>')


def article_card(a, rel):
    return (f'<div class="digest-card"><p class="cat-line"><span class="cat">{escape(a["category"])}</span>'
            f' <span class="note">{escape(a["date"])}</span></p>'
            f'<h3><a href="{rel}articles/{a["slug"]}/index.html">{escape(a["title"])}</a></h3>'
            f'<p class="note">{escape(a["description"])}</p></div>')


def h2h_section(m, matches_by_year):
    pair = [(y, x) for y, x in h2h_list(m["home"], m["away"], matches_by_year)
            if x["id"] != m["id"]]
    if not pair:
        return ""
    a = m["home"]
    wins = sum(1 for _, x in pair if result_mark(x, a) == "○")
    draws = sum(1 for _, x in pair if result_mark(x, a) == "△")
    losses = len(pair) - wins - draws
    rows = "".join(
        f'<tr><td>{y}年</td><td>{date_jp(x["date"]) if x["date"] else "—"}</td>'
        f'<td>{escape(x["home"])} {x["home_score"]} - {x["away_score"]} {escape(x["away"])}</td>'
        f'<td>{badge(result_mark(x, a))}</td></tr>'
        for y, x in pair[:6])
    return ('<section><h2>過去の対戦</h2>'
            f'<p>直近の直接対決は{escape(a)}から見て'
            f'<strong>{wins}勝{draws}分{losses}敗</strong>（過去{len(pair)}試合）。</p>'
            '<div class="tbl"><table><thead><tr><th>年度</th><th>日付</th><th>結果</th>'
            f'<th>{escape(a)}</th></tr></thead><tbody>{rows}</tbody></table></div></section>')


def preview_sections(m, matches, standings):
    body = ""
    rows = ""
    for t in (m["home"], m["away"]):
        e = next((x for x in standings.get(m["category"], []) if x["team"] == t), None)
        if e:
            rows += (f'<tr><td>{escape(t)}</td><td>{e["rank"]}位</td>'
                     f'<td>{e["points"]}</td><td>{e["wins"]}-{e["draws"]}-{e["losses"]}</td>'
                     f'<td>{escape(str(e["goal_diff"]))}</td></tr>')
    if rows:
        body += ('<section><h2>両チームの今季成績</h2>'
                 '<div class="tbl"><table><thead><tr><th>チーム</th><th>順位</th><th>勝点</th>'
                 '<th>勝-分-敗</th><th>得失</th></tr></thead>'
                 f'<tbody>{rows}</tbody></table></div></section>')
    for t in (m["home"], m["away"]):
        rec = recent_results(t, matches)
        if not rec:
            continue
        rows = "".join(
            f'<tr><td>{date_jp(x["date"])}</td><td>{badge(result_mark(x, t))}</td>'
            f'<td>{escape(x["home"])} {x["home_score"]} - {x["away_score"]} {escape(x["away"])}</td></tr>'
            for x in rec)
        body += (f'<section><h2>{escape(t)}の直近の試合</h2>'
                 '<div class="tbl"><table><thead><tr><th>日付</th><th>勝敗</th><th>結果</th></tr></thead>'
                 f'<tbody>{rows}</tbody></table></div></section>')
    return body


# ---------------------------------------------------------------- portal

def build_portal(leagues, articles, meta):
    rel = ""
    total_teams = sum(len(lg["teams"]) for lg in leagues)
    regions_present = [r for r in REGION_ORDER if any(lg["meta"]["region"] == r for lg in leagues)]
    region_kicker = "・".join(regions_present) + "の大学サッカー"
    body = ('<div class="hero">'
            '<img class="hero-img" src="assets/hero.jpg" alt="" width="1440" height="810">'
            '<div class="hero-text">'
            f'<p class="hero-kicker">{escape(region_kicker)}</p>'
            '<h1>大学サッカーの試合結果・日程・順位を毎日更新</h1>'
            f'<p class="hero-sub">全{len(leagues)}カテゴリ・{total_teams}チームの結果・順位・過去の対戦データを掲載　|　最終更新 {escape(meta["fetched_at"][:10])}</p>'
            '</div>'
            '</div>')
    body += tournament_note(rel)
    for region in REGION_ORDER:
        region_leagues = [lg for lg in leagues if lg["meta"]["region"] == region]
        if not region_leagues:
            continue
        groups = list(dict.fromkeys(lg["meta"]["group"] for lg in region_leagues))
        body += f'<section><h2>{escape(region)}の大学サッカー</h2>'
        for group in groups:
            cards = ""
            for lg in region_leagues:
                if lg["meta"]["group"] != group:
                    continue
                played = sum(1 for m in lg["matches"] if m["status"] == "played")
                cards += (f'<div class="digest-card"><h3><a href="{lg["code"]}/index.html">'
                          f'{escape(lg["label"])}</a></h3>'
                          f'<p class="cat-line"><span class="cat">チーム {len(lg["teams"])}</span> '
                          f'<span class="cat">消化 {played}/{len(lg["matches"])}試合</span></p></div>')
            if cards:
                if len(groups) > 1:
                    body += f'<h3>{escape(group)}</h3>'
                body += f'<div class="digest">{cards}</div>'
        body += '</section>'
        if region == regions_present[0]:
            body += gakuchika_data_band("home")
    body += support_section_html()
    recent = []
    for lg in leagues:
        for m in lg["matches"]:
            if m["status"] == "played" and m["date"]:
                recent.append((m["date"], lg, m))
    recent.sort(key=lambda x: x[0], reverse=True)
    rows = "".join(match_row(m, "", league_label=lg["label"], league_code=lg["code"])
                   for _, lg, m in recent[:10])
    if rows:
        body += ('<section><h2>最新結果</h2>' + match_table(rows, with_league=True)
                 + '</section>')
    if articles:
        body += ('<section><h2>読みもの</h2><div class="digest">'
                 + "".join(article_card(a, rel) for a in articles[:3])
                 + f'</div><p class="more"><a class="cta" href="articles/index.html">読みもの一覧へ →</a></p></section>')
    write_page("", page(rel, "サッカーマニア | 大学サッカーの試合結果・順位・データ", body, meta,
                        path="", page_type="home",
                        desc=f"{region_kicker}の試合結果・日程・順位表を毎日更新。過去の対戦データも掲載。"))


# ---------------------------------------------------------------- league pages

SYSTEM_GUIDES = {
    "kansai": ("kansai-university-soccer-league-system", "関西学生サッカーリーグの仕組み（1部〜4部の構成と入替戦・順位表の見方）"),
    "kanto": ("kanto-university-soccer-league-system", "関東大学サッカーリーグの仕組み（入替戦と順位表の見方）"),
    "tohoku": ("tohoku-university-soccer-league-system", "東北地区大学サッカーリーグの仕組み（入替戦・昇格戦のルール）"),
    "hokushinetsu": ("hokushinetsu-university-soccer-league-system", "北信越大学サッカーリーグの仕組み"),
}


def system_guide_note(code, R, articles):
    """リーグ別ページ→リーグの仕組み解説記事への内部リンク（1ページ1本・index-lane-link）。"""
    g = SYSTEM_GUIDES.get(code.split("-")[0])
    if not g or not any(a["slug"] == g[0] for a in articles):
        return ""
    return (f'<!-- index-lane-link --><p class="note">入替戦や順位の決まり方は、'
            f'<a href="{R}articles/{g[0]}/index.html">{escape(g[1])}</a>で解説しています。</p>')


# インデックス未登録レーンの内部リンク補強（2026-11-05）。(リーグコード, ページ種別) -> (記事slug, アンカー, 導入文)
LANE_LINKS = {
    ("kansai-2-2026", "standings"): ("review-kansai-2-20260627", "関西学生サッカーリーグ2部 6月27日の結果まとめ", "6月下旬の節での順位の動きは"),
    ("kansai-2-2026", "schedule"): ("review-kansai-2-20260627", "関西学生サッカーリーグ2部 6月27日の結果まとめ", "6月27日の節のスコアと順位表は"),
    ("kansai-2-2026", "index"): ("review-kansai-2-20260524", "関西学生サッカーリーグ2部 5月24日の結果まとめ", "5月下旬の節の結果は"),
    ("kansai-2-2026", "teams"): ("review-kansai-2-20260524", "関西学生サッカーリーグ2部 5月24日の結果まとめ", "各チームの5月下旬の戦いぶりは"),
    ("tohoku-2-2026", "schedule"): ("review-tohoku-2-20260627", "東北地区大学サッカーリーグ2部 6月27日の結果まとめ", "6月27日の節の結果と順位表は"),
    ("tohoku-2-2026", "standings"): ("review-tohoku-2-20260627", "東北地区大学サッカーリーグ2部 6月27日の結果まとめ", "6月下旬の2部の勝点争いは"),
    ("kansai-1-2026", "standings"): ("review-kansai-1-20260919", "関西学生サッカーリーグ1部 9月19日の結果まとめ", "秋の1部の勝点の動きは"),
    ("kansai-1-2026", "schedule"): ("review-kansai-1-20260919", "関西学生サッカーリーグ1部 9月19日の結果まとめ", "9月19日の節のスコアは"),
}


def lane_note(code, kind, R):
    v = LANE_LINKS.get((code, kind))
    if not v:
        return ""
    slug, anchor, lead = v
    return (f'<!-- index-lane-link --><p class="note">{escape(lead)}'
            f'<a href="{R}articles/{slug}/index.html">{escape(anchor)}</a>で確認できます。</p>')


# リーグトップ（/<code>/）だけに効く個別上書き。題名・説明文・H1直下の導入文。
# 他リーグ・他ページは従来のテンプレートのまま（キーに無いコードは何も変わらない）。
def _hokushinetsu1_top_intro(lg, R):
    st = lg["standings"]
    top = None
    for entries in st.values():
        if entries:
            top = entries[0]
            break
    now = ""
    if top:
        now = (f'現在の首位は{escape(top["team"])}（勝点{top["points"]}・{top["games"]}試合消化）です。')
    return (
        '<p>北信越大学サッカーリーグ1部は、北信越大学サッカー連盟が主催する第54回大会（2026年度）で、'
        f'{len(lg["teams"])}チームが前期7節・後期7節の2回戦総当たり（全14節）で争います。'
        '順位は勝点（勝ち3・引き分け1・負け0）の多い順で、勝点が並ぶと得失点差などで決まります。'
        f'{now}'
        '下の順位表は試合結果から編集部が集計した参考値なので、公式の発表は'
        '<a href="https://hufl.info/league/schedule-div1/">北信越大学サッカー連盟の1部日程・結果ページ</a>で確認できます。</p>'
        f'<p>順位表だけを見たい方は<a href="{R}hokushinetsu-1-2026/standings/index.html">1部の順位表ページ</a>、'
        f'試合ごとのスコアは<a href="{R}hokushinetsu-1-2026/schedule/index.html">日程・結果ページ</a>へ。'
        f'1部・2部の構成や入替戦の考え方は<a href="{R}articles/hokushinetsu-university-soccer-league-system/index.html">北信越大学サッカーリーグの仕組み</a>で解説しています。</p>'
    )


LEAGUE_TOP_OVERRIDES = {
    "hokushinetsu-1-2026": {
        "title": "北信越大学サッカーリーグ1部 順位表2026｜日程・試合結果",
        "desc": "北信越大学サッカーリーグ1部（第54回・8チーム）の2026年順位表・日程・試合結果を毎日更新。勝点の決まり方、昇降格の考え方は仕組み解説へ。",
        "intro": _hokushinetsu1_top_intro,
    },
}


# リーグごとの回戦数（同じ組が何回当たるか）。ここに無いリーグは、組ごとの試合数の最頻値を使う
LEAGUE_ROUNDS = {"kanto-1": 2, "kanto-2": 2, "kansai-1": 2, "kansai-2": 2,
                 "tohoku-1": 2, "tohoku-2": 1, "hokushinetsu-1": 2, "hokushinetsu-2": 1}


def league_rounds(lg, pair_counts):
    known = LEAGUE_ROUNDS.get(lg["code"].rsplit("-", 1)[0])
    if known:
        return known
    counts = list(pair_counts)
    return max(sorted(set(counts)), key=counts.count) if counts else 1


def hoshitori_skip_reasons(lg):
    """元データに重複・欠けの疑いがあるリーグ・ブロックでは星取表を出さない。当たった条件のリストを返す（空なら出してよい）。
    (a) 順位表に同じ slug の行が2回以上ある（表記違いの重複）
    (b) どの組も試合数が回戦数以下であること（超える組がある）
    (c) 同じ組に、スコアが同じで日付の有無だけが違う試合がある（日付つきと tbd- の重複の疑い）
    (d) 日付なしの試合がある（星取表のセルは日付順に並べる）
    (e) シーズンが終わっているリーグで、全チームの試合数が同じでない（公式に試合が無い組は、注記つきで数から外す）"""
    reasons = []
    for entries in lg["standings"].values():
        slugs = [e["slug"] for e in entries]
        if len(slugs) != len(set(slugs)):
            reasons.append("(a) 順位表に同じ slug の行が複数ある")
            break
    pairs = {}
    for m in lg["matches"]:
        pairs.setdefault(frozenset((m["home_slug"], m["away_slug"])), []).append(m)
    if pairs:
        rounds = league_rounds(lg, [len(v) for v in pairs.values()])
        if any(len(v) > rounds for v in pairs.values()):
            reasons.append(f"(b) 同じ組の試合数が回戦数（{rounds}）を超えている組がある")
    for k, ms in pairs.items():
        first = sorted(k)[0]
        def sc(m):
            return (m["home_score"], m["away_score"]) if m["home_slug"] == first else (m["away_score"], m["home_score"])
        dated = {sc(m) for m in ms if m["date"]}
        if any(not m["date"] and sc(m) in dated for m in ms):
            reasons.append("(c) 同じ組に、スコアが同じで日付が無い試合がある")
            break
    if any(not m["date"] for m in lg["matches"]):
        reasons.append("(d) 日付なしの試合がある")
    meta = lg.get("meta", {})
    if meta.get("season_complete"):
        games = {}
        for m in lg["matches"]:
            for slug in (m["home_slug"], m["away_slug"]):
                games[slug] = games.get(slug, 0) + 1
        for leg in meta.get("missing_legs", []):   # 公式に試合が無い組は、数から外す
            for slug in (leg["home_slug"], leg["away_slug"]):
                games[slug] = games.get(slug, 0) + leg["expected"] - leg["played"]
        if len(set(games.values())) > 1:
            reasons.append("(e) シーズン終了後なのに、チームごとの試合数がそろっていない")
    return reasons


def missing_leg_matches(lg):
    """公式の結果一覧に掲載の無い試合（meta の missing_legs）を、星取表で注記つきのマスにするための void の試合にする。"""
    out = []
    for leg in lg.get("meta", {}).get("missing_legs", []):
        for _ in range(leg["expected"] - leg["played"]):
            out.append({"date": None, "home": leg["home_slug"], "away": leg["away_slug"],
                        "home_score": None, "away_score": None, "status": "void",
                        "url": None, "label": "公式の結果一覧に掲載なし"})
    return out


def missing_legs_note(lg):
    """順位表ページの注記。公式の結果一覧に掲載の無い試合があるとき、その組と、順位が公式と異なる場合があることを書く。"""
    legs = lg.get("meta", {}).get("missing_legs", [])
    if not legs:
        return ""
    items = "、".join(f'{leg["home"]} 対 {leg["away"]}' for leg in legs)
    return ('<p class="note">※公式の結果一覧に掲載の無い試合があります（' + escape(items) + '）。'
            'この試合を含まない集計のため、順位が公式の最終順位と異なる場合があります。'
            '星取表では「公式の結果一覧に掲載なし」と表示しています。</p>')


def standings_nav_blocks(lg, L, today):
    """順位表ページの回遊ブロック（星取表・直近の結果と次の試合・ほかのリーグ・目的別の入口）。共通部品 standings_nav に
    このサイトのデータを正規化して渡す。L はこのページから見たリーグ直下。
    順位表に同じ学校が表記違い（「信州大」「信州大学」）で2行ある場合は、slug が同じ最初の行だけを星取表に使う。"""
    blocks = []
    for name, entries in lg["standings"].items():
        teams, seen = [], set()
        for e in entries:
            if e["slug"] in seen:
                continue
            seen.add(e["slug"])
            teams.append({"slug": e["slug"], "name": e["team"], "url": f'{L}clubs/{e["slug"]}/index.html'})
        if not teams:
            continue
        ms = []
        for m in lg["matches"]:
            if m["home_slug"] not in seen or m["away_slug"] not in seen:
                continue
            status = m["status"] if m["status"] in ("played", "scheduled") else "void"
            ms.append({"date": m["date"] or None, "home": m["home_slug"], "away": m["away_slug"],
                       "home_score": m.get("home_score"), "away_score": m.get("away_score"), "status": status,
                       "url": f'{L}matches/{m["id"]}/index.html', "label": m.get("note") or None})
        ms += [m for m in missing_leg_matches(lg) if m["home"] in seen and m["away"] in seen]
        blocks.append({"name": name, "teams": teams, "matches": ms})
    leagues = [{"label": o["label"], "url": f'{L}../{o["code"]}/standings/index.html',
                "family": (o["meta"].get("region"), o["meta"].get("group")), "self": o["code"] == lg["code"]}
               for o in _standings_leagues]
    shukatsu = (f'<p>{escape(SHUKATSU_BAND_SUB)}</p><p>'
                + pr_link(SHUKATSU_ENTRY_URL, f"{SHUKATSU_BAND_LABEL} →", "cv_shukatsu_click",
                          position=standings_nav.POS_ENTRY_SHUKATSU) + '</p>')
    sponsor = '<p>' + pr_link(SPONSOR_ENTRY_URL, SPONSOR_ROW_LABEL, "cv_sponsor_click",
                              position=standings_nav.POS_ENTRY_SPONSOR) + '</p>'
    out = standings_nav.standings_blocks(blocks, today=today, schedule_url=f"{L}schedule/index.html",
                                         leagues=leagues, entry_shukatsu=shukatsu, entry_sponsor=sponsor)
    reasons = hoshitori_skip_reasons(lg)
    if reasons:
        out["hoshitori"] = ""
        print(f"[warn] {lg['code']}: 元データに重複の疑いがあるため星取表を出しません: " + " / ".join(reasons))
    return out


def standings_link_missing(body, L):
    """本文（main の中）に、そのリーグの順位表ページ（L は本文のページから見たリーグ直下）へのリンクが1本も無いか。"""
    return not re.search(rf'href="{re.escape(L)}standings/(?:index\.html)?"', body)


def add_standings_back_link(body, kind, L, path):
    """試合ページ・チームページの本文から、そのリーグの順位表ページへ戻る道（F）。リンクが既にあれば足さない。
    比較中のページには足さない。kind は "match" または "team"。"""
    if standings_nav.in_holdout(path, related.holdout()) or not standings_link_missing(body, L):
        return body
    pos = "match_to_standings" if kind == "match" else "team_to_standings"
    link = f'<p><a href="{L}standings/index.html" data-position="{pos}">順位表を見る →</a></p>'
    marker = "所属。</p>" if kind == "team" else "</p>"   # チームページは「リーグ名 所属。」の行、試合ページはパンくずの行の直後
    i = body.find(marker)
    if i < 0:
        return link + body
    i += len(marker)
    return body[:i] + link + body[i:]


def build_league(lg, articles):
    code = lg["code"]
    meta, matches, standings = lg["meta"], lg["matches"], lg["standings"]
    league_name = meta["league"]
    today = related.today_jst().isoformat()

    # ---- league top
    R, L = "../", ""
    sub = league_subnav(lg, L)
    played = [m for m in matches if m["status"] == "played"]
    scheduled = [m for m in matches if m["status"] == "scheduled"]
    upcoming = [m for m in scheduled if m["date"] and m["date"] >= today][:8]
    awaiting = [m for m in scheduled if m["date"] and m["date"] < today]
    recent = newest_first([m for m in played if m["date"]])[:8]

    body = f'<h1>{escape(league_name)}</h1>'
    body += f'<p class="lead">試合結果・日程・順位表を毎日更新。チーム{len(lg["teams"])}・全{len(matches)}試合。</p>'
    top_ov = LEAGUE_TOP_OVERRIDES.get(code, {})
    if top_ov.get("intro"):
        body += '<section class="league-intro">' + top_ov["intro"](lg, "../") + '</section>'
    if recent:
        body += ('<section><h2>最新の試合結果</h2>'
                 + match_table("".join(match_row(m, L) for m in recent))
                 + f'<p class="more"><a class="cta" href="{L}schedule/index.html">全試合の日程・結果 →</a></p></section>')
    if upcoming:
        body += ('<section><h2>今後の試合</h2>'
                 + match_table("".join(match_row(m, L) for m in upcoming)) + '</section>')
    if awaiting:
        body += ('<section><h2>結果反映待ちの試合</h2>'
                 '<p class="note">連盟の公表データにまだスコアが入っていない日程（延期の可能性あり）。</p>'
                 + match_table("".join(match_row(m, L) for m in awaiting)) + '</section>')
    for block, entries in standings.items():
        if entries:
            body += '<section><h2>順位表</h2>' + standings_table(block, entries, L) + '</section>'
    body += system_guide_note(code, R, articles)
    body += lane_note(code, "index", R)
    body += tournament_note(R, code)
    body += gakuchika_data_band("league")
    body += related_block("league", league_name, articles, R, lg, body)
    write_page(code, page(R, top_ov.get("title", f'{league_name} 試合結果・日程・順位表 | サッカーマニア'), body, meta,
                          path=f"{code}/",
                          desc=top_ov.get("desc", f'{league_name}の試合結果・日程・順位表・チーム戦績を毎日更新。'),
                          subnav=sub, page_type="league"))

    # ---- schedule / standings / teams
    R, L = "../../", "../"
    sub = league_subnav(lg, L)
    body = f'<h1>試合日程・結果</h1><p class="lead">{escape(league_name)}</p>'
    upcoming_all = [m for m in scheduled if m["date"] and m["date"] >= today]
    if upcoming_all:
        body += ('<section><h2>今後の試合</h2>'
                 + match_table("".join(match_row(m, L) for m in upcoming_all)) + "</section>")
    body += ('<section><h2>試合結果</h2>'
             + match_table("".join(match_row(m, L) for m in newest_first(played))) + "</section>")
    if awaiting:
        body += ('<section><h2>結果反映待ちの試合</h2>'
                 + match_table("".join(match_row(m, L) for m in awaiting)) + "</section>")
    body += lane_note(code, "schedule", R)
    body += gakuchika_data_band("schedule")
    body += related_block("schedule", league_name, articles, R, lg, body)
    body += contact_cta(R, "schedule")
    write_page(f"{code}/schedule",
               page(R, f'試合日程・結果 | {league_name} | サッカーマニア', body, meta,
                    path=f"{code}/schedule/", desc=f'{league_name}の全試合日程と結果の一覧。',
                    subnav=sub, page_type="schedule"))

    body = f'<h1>順位表</h1><p class="lead">{escape(league_name)}</p>'
    # 新ブロック（回遊用）は、比較中のページ（holdout）では出さない。期限（holdout.json の until）後は自動で出る
    nav = None if standings_nav.in_holdout(f"/{code}/standings/", related.holdout()) else standings_nav_blocks(lg, L, today)
    if nav is not None:
        body += tournament_note(R, page=f"/{code}/standings/", today=today, position=standings_nav.POS_TOURNAMENT)
    for block, entries in standings.items():
        if entries:
            body += standings_table(block, entries, L)
    body += '<p class="note">※順位・勝ち点は勝ち点3・分け1・敗け0の集計です。関西学生サッカー連盟は公式順位表、関東・東北・北信越は試合結果から編集部が算出した参考値です。公式発表は各連盟の発表をご確認ください。</p>'
    body += missing_legs_note(lg)
    body += system_guide_note(code, R, articles)
    body += lane_note(code, "standings", R)
    if nav is not None:
        body += nav["hoshitori"] + nav["recent"] + nav["switch"] + nav["entry"]
    body += gakuchika_data_band("standings")
    body += related_block("standings", league_name, articles, R, lg, body)
    body += contact_cta(R, "standings")
    write_page(f"{code}/standings",
               page(R, f'順位表 | {league_name} | サッカーマニア', body, meta,
                    path=f"{code}/standings/", desc=f'{league_name}の順位表。勝点・得失点差を毎日更新。',
                    subnav=sub, page_type="standings"))

    body = f'<h1>チーム一覧</h1><p class="lead">{escape(league_name)}</p>'
    links = "".join(
        f'<li><a href="{L}clubs/{t["slug"]}/index.html">{escape(t["team"])}</a></li>'
        for t in sorted(lg["teams"].values(), key=lambda x: x["team"]))
    body += f'<ul class="team-list">{links}</ul>'
    body += lane_note(code, "teams", R)
    write_page(f"{code}/teams",
               page(R, f'チーム一覧 | {league_name} | サッカーマニア', body, meta,
                    path=f"{code}/teams/", desc=f'{league_name}参加全チームの一覧。',
                    subnav=sub, page_type="teams"))

    # ---- club pages
    R, L = "../../../", "../../"
    sub = league_subnav(lg, L)
    for team, info in lg["teams"].items():
        slug, block = info["slug"], info["block"]
        name = club_label(team)
        my_matches = [m for m in matches if team in (m["home"], m["away"])]
        my_played = [m for m in my_matches if m["status"] == "played"]
        my_upcoming = [m for m in my_matches if m["status"] == "scheduled"]
        entry = next((e for e in standings.get(block, []) if e["team"] == team), None)

        body = (f'<p class="breadcrumb"><a href="{R}index.html">トップ</a> › '
                f'<a href="{L}index.html">{escape(lg["label"])}</a> › {escape(name)}</p>')
        body += f'<h1>{escape(name)}</h1>'
        body += f'<p class="lead">{escape(league_name)} 所属。</p>'
        if entry:
            body += ('<section><h2>現在の戦績</h2><div class="stat-row">'
                     f'<div class="stat"><span class="num">{entry["rank"]}</span>位</div>'
                     f'<div class="stat"><span class="num">{entry["points"]}</span>勝ち点</div>'
                     f'<div class="stat"><span class="num">{entry["wins"]}-{entry["draws"]}-{entry["losses"]}</span>勝-分-敗</div>'
                     f'<div class="stat"><span class="num">{escape(str(entry["goal_diff"]))}</span>得失点差</div>'
                     '</div></section>')
        if my_played:
            body += ('<section><h2>試合結果</h2>'
                     + match_table("".join(match_row(m, L) for m in newest_first(my_played)))
                     + "</section>")
        if my_upcoming:
            body += ('<section><h2>今後の日程</h2>'
                     + match_table("".join(match_row(m, L) for m in my_upcoming))
                     + "</section>")
        season_rows = ""
        for h in lg["hist"]:
            for hblock, entries in h["standings"].items():
                e = next((x for x in entries if x["team"] == team), None)
                if e:
                    season_rows += (f'<tr><td>{h["year"]}年</td>'
                                    f'<td>{e["rank"]}位</td>'
                                    f'<td>{e["wins"]}-{e["draws"]}-{e["losses"]}</td>'
                                    f'<td>{e["gf"]} - {e["ga"]}</td></tr>')
        if season_rows:
            body += ('<section><h2>年度別成績</h2>'
                     '<div class="tbl"><table><thead><tr><th>年度</th><th>順位</th>'
                     '<th>勝-分-敗</th><th>総得点-総失点</th></tr></thead>'
                     f'<tbody>{season_rows}</tbody></table></div>'
                     '<p class="note">※順位は試合結果から編集部が算出した参考値です。</p></section>')
        body += related_block("team", team, articles, R, lg, body)
        body += contact_cta(R, "team")
        body += contact_feature_cta(R)
        body += sponsor_block()
        body += shukatsu_cta_band("shukatsu_cta_band_team")
        body = add_standings_back_link(body, "team", L, f"/{code}/clubs/{slug}/")
        write_page(f"{code}/clubs/{slug}",
                   page(R, f'{name} 試合結果・日程・戦績 | サッカーマニア', body, meta,
                        path=f"{code}/clubs/{slug}/",
                        desc=f'{name}の試合結果・今後の日程・戦績。{league_name}所属。',
                        subnav=sub, sticky=sticky_bar(), page_type="team"))

    # ---- match pages
    for m in matches:
        report = match_report(m, standings, league_name)
        body = (f'<p class="breadcrumb"><a href="{R}index.html">トップ</a> › '
                f'<a href="{L}index.html">{escape(lg["label"])}</a> › '
                f'<a href="{L}schedule/index.html">日程・結果</a></p>')
        body += f'<h1>{escape(match_headline(m))}</h1>'
        body += f'<p class="report">{escape(report)}</p>'
        if m["status"] == "scheduled":
            body += preview_sections(m, matches, standings)
        body += h2h_section(m, lg["matches_by_year"])
        d = date_jp(m["date"], with_year=True) if m["date"] else "未定"
        body += ('<div class="tbl"><table class="detail"><tbody>'
                 f'<tr><th>日付</th><td>{d}</td></tr>'
                 f'<tr><th>時間</th><td>{escape(m["time"])}</td></tr>'
                 f'<tr><th>会場</th><td>{escape(m["venue"])}</td></tr>'
                 f'<tr><th>スコア</th><td>{score_str(m)}</td></tr>'
                 '</tbody></table></div>')
        body += ('<p class="links">'
                 f'<a href="{L}clubs/{m["home_slug"]}/index.html">{escape(m["home"])}のページ</a> / '
                 f'<a href="{L}clubs/{m["away_slug"]}/index.html">{escape(m["away"])}のページ</a></p>')
        body += gakuchika_data_band("match")
        body += related_block("match", [m["home"], m["away"]], articles, R, lg, body)
        body += contact_cta(R, "match")
        body = add_standings_back_link(body, "match", L, f"/{code}/matches/{m['id']}/")
        write_page(f"{code}/matches/{m['id']}",
                   page(R, match_headline(m) + f' | {lg["label"]} | サッカーマニア', body, meta,
                        path=f"{code}/matches/{m['id']}/", desc=report[:120], og_type="article",
                        extra_head=jsonld_sports_event(m, league_name),
                        subnav=sub, page_type="match"))

    build_match_redirects(lg)

    # ---- records
    if lg["has_records"]:
        build_records(lg)


def build_match_redirects(lg):
    """data/leagues/<リーグ>/redirects.json（旧い試合ページの id → 今の id）にある旧 URL に、
    今の試合ページへ転送する小さなページを置く。検索結果に出さない（noindex）・サイトマップに載せない。"""
    f = DATA / "leagues" / lg["code"] / "redirects.json"
    if not f.exists():
        return
    ids = {m["id"] for m in lg["matches"]}
    for old, new in sorted(json.loads(f.read_text(encoding="utf-8")).items()):
        if old in ids or new not in ids:
            continue
        target = f'{SITE_BASE}{lg["code"]}/matches/{new}/'
        write_page(f'{lg["code"]}/matches/{old}', "\n".join([
            '<!DOCTYPE html>',
            '<html lang="ja">',
            '<head>',
            '<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            '<title>試合ページは移動しました | サッカーマニア</title>',
            '<meta name="robots" content="noindex, follow">',
            f'<link rel="canonical" href="{escape(target)}">',
            f'<meta http-equiv="refresh" content="0; url=../{escape(new)}/">',
            '</head>',
            '<body>',
            f'<p>この試合のページは<a href="../{escape(new)}/">こちら</a>に移動しました。</p>',
            '</body>',
            '</html>', ""]))


def build_records(lg):
    code, meta = lg["code"], lg["meta"]
    R, L = "../../", "../"
    sub = league_subnav(lg, L)
    all_played = [(y, m) for y, ms in lg["matches_by_year"] for m in ms if m["status"] == "played"]
    total_goals = sum(m["home_score"] + m["away_score"] for _, m in all_played)

    def match_label(m):
        return f'{m["home"]} {m["home_score"]} - {m["away_score"]} {m["away"]}'

    body = (f'<h1>記録室</h1>'
            f'<p class="lead">{escape(lg["label"])} 過去{len(lg["matches_by_year"])}シーズン・'
            f'全{len(all_played)}試合（総得点{total_goals}）のデータから記録を集計しています。</p>')

    high = sorted(all_played, key=lambda ym: ym[1]["home_score"] + ym[1]["away_score"], reverse=True)[:5]
    rows = "".join(
        f'<tr><td>{y}年</td><td>{date_jp(m["date"]) if m["date"] else "—"}</td>'
        f'<td>{escape(match_label(m))}</td><td class="score">{m["home_score"] + m["away_score"]}</td></tr>'
        for y, m in high)
    body += ('<section><h2>最多合計得点試合 TOP5</h2>'
             '<div class="tbl"><table><thead><tr><th>年度</th><th>日付</th>'
             f'<th>試合</th><th>合計</th></tr></thead><tbody>{rows}</tbody></table></div></section>')

    blow = sorted(all_played, key=lambda ym: abs(ym[1]["home_score"] - ym[1]["away_score"]), reverse=True)[:5]
    rows = "".join(
        f'<tr><td>{y}年</td><td>{date_jp(m["date"]) if m["date"] else "—"}</td>'
        f'<td>{escape(match_label(m))}</td><td class="score">{abs(m["home_score"] - m["away_score"])}</td></tr>'
        for y, m in blow)
    body += ('<section><h2>最大得点差試合 TOP5</h2>'
             '<div class="tbl"><table><thead><tr><th>年度</th><th>日付</th>'
             f'<th>試合</th><th>点差</th></tr></thead><tbody>{rows}</tbody></table></div></section>')

    rec: dict[str, dict] = {}
    for _, m in all_played:
        for team, gf, ga in ((m["home"], m["home_score"], m["away_score"]),
                             (m["away"], m["away_score"], m["home_score"])):
            e = rec.setdefault(team, {"games": 0, "wins": 0, "draws": 0, "losses": 0,
                                      "gf": 0, "ga": 0})
            e["games"] += 1
            e["gf"] += gf
            e["ga"] += ga
            if gf > ga:
                e["wins"] += 1
            elif gf == ga:
                e["draws"] += 1
            else:
                e["losses"] += 1
    ranked = sorted(
        ((t, e) for t, e in rec.items() if e["games"] >= 10),
        key=lambda te: te[1]["wins"] / te[1]["games"], reverse=True)[:15]
    rows = ""
    for i, (t, e) in enumerate(ranked, 1):
        name = (f'<a href="{L}clubs/{lg["teams"][t]["slug"]}/index.html">{escape(t)}</a>'
                if t in lg["teams"] else escape(t))
        rows += (f'<tr><td class="rank">{i}</td><td>{name}</td><td>{e["games"]}</td>'
                 f'<td>{e["wins"]}-{e["draws"]}-{e["losses"]}</td>'
                 f'<td><strong>{e["wins"] / e["games"]:.3f}</strong></td>'
                 f'<td>{e["gf"]} - {e["ga"]}</td></tr>')
    if rows:
        body += ('<section><h2>通算勝率ランキング（10試合以上）</h2>'
                 '<div class="tbl"><table><thead><tr><th>#</th><th>チーム</th><th>試合</th>'
                 '<th>勝-分-敗</th><th>勝率</th><th>総得点-総失点</th></tr></thead>'
                 f'<tbody>{rows}</tbody></table></div></section>')

    rows = ""
    for h in lg["hist"]:
        for block, entries in h["standings"].items():
            top = next((e for e in entries if e["rank"] == 1), None)
            if top:
                name = (f'<a href="{L}clubs/{lg["teams"][top["team"]]["slug"]}/index.html">{escape(top["team"])}</a>'
                        if top["team"] in lg["teams"] else escape(top["team"]))
                rows += (f'<tr><td>{h["year"]}年</td><td>{name}</td>'
                         f'<td>{top["wins"]}-{top["draws"]}-{top["losses"]}</td></tr>')
    if rows:
        body += ('<section><h2>年度別優勝</h2>'
                 '<div class="tbl"><table><thead><tr><th>年度</th><th>チーム</th>'
                 f'<th>成績</th></tr></thead><tbody>{rows}</tbody></table></div>'
                 '<p class="note">※順位は試合結果から編集部が算出した参考値です。公式記録は'
                 f'<a href="{escape(meta["source_url"])}">{escape(meta["source"])}</a>をご確認ください。</p></section>')

    rows = "".join(
        f'<tr><td><a href="{L}clubs/{entries[0]["slug"]}/index.html">{escape(entries[0]["team"])}</a></td>'
        f'<td>{entries[0]["points"]}</td></tr>'
        for block, entries in lg["standings"].items() if entries)
    if rows:
        body += ('<section><h2>今シーズンの首位（進行中）</h2>'
                 '<div class="tbl"><table><thead><tr><th>首位</th><th>勝点</th></tr></thead>'
                 f'<tbody>{rows}</tbody></table></div></section>')

    write_page(f"{code}/records",
               page(R, f'記録室（歴代記録・通算成績） | {lg["label"]} | サッカーマニア', body, meta,
                    path=f"{code}/records/",
                    desc=f'{meta["league"]}の歴代記録。最多得点試合、通算勝率ランキング、年度別優勝を試合データから集計。',
                    subnav=sub))


# ---------------------------------------------------------------- global pages

def build_articles(articles, meta):
    if not articles:
        return
    rel = "../"
    cards = "".join(article_card(a, rel) for a in articles)
    body = ('<h1>読みもの</h1>'
            '<p class="lead">戦術・練習・チーム運営・分析 ― 大学サッカーの現場で使える知見をまとめています。</p>'
            f'<div class="digest">{cards}</div>')
    write_page("articles",
               page(rel, "読みもの（戦術・練習・チーム運営・分析） | サッカーマニア", body, meta,
                    path="articles/",
                    desc="大学サッカーの戦術・練習メニュー・チーム運営・映像分析の実践的なノウハウ記事。",
                    page_type="article_index"))
    rel = "../../"
    glossary_terms = load_glossary_terms()
    for a in articles:
        others = related.pick(a, articles, n=6)
        related_html = "".join(
            f'<li><a href="../{x["slug"]}/index.html">{escape(x["title"])}</a></li>'
            for x in others)
        body = (f'<p class="breadcrumb"><a href="{rel}index.html">トップ</a> › '
                f'<a href="{rel}articles/index.html">読みもの</a> › {escape(a["category"])}</p>')
        body += (f'<p class="cat-line"><span class="cat">{escape(a["category"])}</span>'
                 f' <span class="note">{escape(a["date"])}</span></p>')
        body += f'<h1>{escape(a["title"])}</h1>'
        if a.get("level") == "入門":
            body += '<p class="level-badge">はじめての方向け</p>'
        art_html = md_to_html(a["body"], rel, a["slug"])
        if glossary_terms and a.get("glossary", "").lower() != "off":
            art_html = apply_glossary(art_html, glossary_terms, rel, article=a["slug"], glossary_link=True)
        body += f'<div class="article">{art_html}</div>'
        if 'class="term"' in art_html:
            body += TERM_TIP_SCRIPT
        body += article_cta_band(a.get("cta", "none"), a.get("category", ""), a["body"])
        body += shukatsu_banner(rel, banner_kind(a.get("category")))
        body += f'<section><h2>あわせて読む</h2><ul>{related_html}</ul></section>'
        jsonld = postprocess.article_jsonld(
            a, site_name="サッカーマニア", site_url=SITE_BASE, canonical=f'{SITE_BASE}articles/{a["slug"]}/',
            image=f"{SITE_BASE}assets/ogp.png" if (ASSETS / "ogp.png").exists() else None)
        write_page(f"articles/{a['slug']}",
                   page(rel, f'{a["title"]} | サッカーマニア', body, meta,
                        path=f'articles/{a["slug"]}/', desc=a["description"], og_type="article",
                        extra_head=jsonld + "\n", sticky=sticky_bar(), page_type="article"))


def _glossary_entries():
    """用語辞典ページ用の (分類, アンカーid, 用語, 説明, 図slug) 一覧。
    data/glossary.json（新形式）優先、無ければ content/glossary.json（旧形式）。"""
    terms = load_glossary_terms()
    if terms:
        return [(t.get("category") or "用語", "term-" + t["id"], t["term"], t["short"], t.get("diagram"))
                for t in terms]
    gfile = ROOT / "content" / "glossary.json"
    if not gfile.exists():
        return []
    return [(t["category"], t.get("id", ""), t["term"], t["def"], None)
            for t in json.loads(gfile.read_text(encoding="utf-8"))]


def build_glossary(meta):
    entries = _glossary_entries()
    if not entries:
        return
    rel = "../"
    cats: dict[str, list] = {}
    for e in entries:
        cats.setdefault(e[0], []).append(e)
    body = ('<h1>サッカー用語辞典</h1>'
            f'<p class="lead">試合観戦や部活動で使われるサッカー用語{len(entries)}語を分野別にまとめました。</p>')
    for cat, items in cats.items():
        rows = ""
        for _, anchor, term, desc, diagram in items:
            img = ""
            if diagram:
                size = svg_size(diagram, f"glossary:{anchor}")
                wh = f' width="{size[0]}" height="{size[1]}"' if size else ""
                img = (f'<img class="gloss-fig" src="{rel}assets/diagrams/{diagram}.svg" '
                       f'alt="{escape(term)}の図" loading="lazy"{wh}>')
            aid = f' id="{escape(anchor)}"' if anchor else ""
            rows += f'<tr{aid}><th>{escape(term)}</th><td>{escape(desc)}{img}</td></tr>'
        body += (f'<section><h2>{escape(cat)}</h2>'
                 f'<div class="tbl"><table class="detail"><tbody>{rows}</tbody></table></div></section>')
    write_page("glossary",
               page(rel, "サッカー用語辞典（ルール・ポジション・技術用語） | サッカーマニア", body, meta,
                    path="glossary/",
                    desc="大学サッカーの用語を分野別に解説。観戦・新入生・保護者向けの用語集。"))


# ---------------------------------------------------------------- contact

CONTACT_FORM_HTML = """<noscript><p class="form-message">このフォームのご利用にはJavaScriptの有効化が必要です。</p></noscript>
<form id="contact-form" class="contact-form">
  <div class="form-row">
    <label for="cf-name">お名前<span class="req">必須</span></label>
    <input type="text" id="cf-name" name="name" required autocomplete="name">
  </div>
  <div class="form-row">
    <label for="cf-affiliation">ご所属</label>
    <input type="text" id="cf-affiliation" name="affiliation" autocomplete="organization">
  </div>
  <div class="form-row">
    <label for="cf-email">メールアドレス<span class="req">必須</span></label>
    <input type="email" id="cf-email" name="email" required autocomplete="email">
  </div>
  <div class="form-row">
    <label for="cf-type">種別<span class="req">必須</span></label>
    <select id="cf-type" name="type" required>
      <option value="">選択してください</option>
      <option value="取材・情報提供">取材・情報提供</option>
      <option value="掲載・広告のご相談">掲載・広告のご相談</option>
      <option value="その他">その他</option>
    </select>
  </div>
  <div class="form-row">
    <label for="cf-body">内容<span class="req">必須</span></label>
    <textarea id="cf-body" name="body" rows="7" required></textarea>
  </div>
  <div class="hp-field" aria-hidden="true">
    <label for="cf-website">ウェブサイト</label>
    <input type="text" id="cf-website" name="website" tabindex="-1" autocomplete="off">
  </div>
  <button type="submit" id="cf-submit" class="cta">送信する</button>
</form>
<p id="cf-message" class="form-message" role="status" aria-live="polite"></p>"""

CONTACT_OFFER_HTML = """<div class="contact-offer">
<h2>部・チームの紹介記事を無料で作成します</h2>
<p>部員・マネージャー・OBOGの方からのご依頼を受け付けています。いただいた情報をもとに編集部が紹介記事を作成し、当サイトに掲載します。費用はかかりません。ご依頼は順次対応します。</p>
<p class="note">下のフォームで種別『取材・情報提供』を選び、大学名・部名と『紹介記事希望』とお書きください。</p>
</div>"""

CONTACT_FORM_JS = """<script>
(function () {
  var form = document.getElementById('contact-form');
  if (!form) return;
  var msg = document.getElementById('cf-message');
  var offerFeature = false;
  try { offerFeature = new URLSearchParams(window.location.search).get('type') === 'feature'; } catch (e) {}
  if (offerFeature) {
    form.type.value = '取材・情報提供';
    if (!form.body.value) { form.body.value = '【紹介記事希望】\\n大学名・部名：\\n'; }
  }
  form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    var payload = {
      mediaKey: '__MEDIA_KEY__',
      name: form.name.value,
      affiliation: form.affiliation.value,
      email: form.email.value,
      type: form.type.value,
      body: form.body.value,
      website: form.website.value
    };
    var elements = form.elements;
    var i;
    for (i = 0; i < elements.length; i++) { elements[i].disabled = true; }
    var submitBtn = document.getElementById('cf-submit');
    var submitLabel = submitBtn ? submitBtn.textContent : '';
    if (submitBtn) { submitBtn.textContent = '送信中…'; }
    msg.textContent = '';
    msg.className = 'form-message';
    fetch('__RELAY_URL__', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    }).then(function (res) {
      return res.json().catch(function () { return { ok: false }; });
    }).then(function (data) {
      if (data && data.ok) {
        if (typeof gtag === 'function') {
          var lead = { form: 'contact', inquiry_type: payload.type };
          if (offerFeature) { lead.offer = 'feature'; }
          gtag('event', 'generate_lead', lead);
        }
        form.style.display = 'none';
        msg.textContent = '送信しました。3営業日以内にご返信します。';
        msg.className = 'form-message form-message-ok';
      } else {
        throw new Error('failed');
      }
    }).catch(function () {
      if (typeof gtag === 'function') { gtag('event', 'contact_submit_error'); }
      msg.textContent = '送信に失敗しました。時間をおいてお試しください。';
      msg.className = 'form-message form-message-error';
      for (i = 0; i < elements.length; i++) { elements[i].disabled = false; }
      if (submitBtn) { submitBtn.textContent = submitLabel; }
    });
  });
})();
</script>"""


def build_contact(meta):
    rel = "../"
    body = ('<h1>お問い合わせ</h1>'
            '<p class="lead">取材・情報提供、掲載・広告のご相談を受け付けています。'
            '3営業日以内にメールでご返信します。</p>')
    body += CONTACT_OFFER_HTML
    body += CONTACT_FORM_HTML
    body += CONTACT_FORM_JS.replace("__MEDIA_KEY__", CONTACT_MEDIA_KEY).replace("__RELAY_URL__", CONTACT_RELAY_URL)
    write_page("contact",
               page(rel, "お問い合わせ | サッカーマニア", body, meta,
                    path="contact/",
                    desc="サッカーマニアへの取材・情報提供、掲載・広告のご相談はこちらから。"))


def build_videos(meta):
    vfile = DATA / "videos.json"
    if not vfile.exists():
        return
    rel = "../"
    vids = json.loads(vfile.read_text(encoding="utf-8"))
    if not vids:
        return
    cats: dict[str, list] = {}
    for v in vids:
        cats.setdefault(v["category"], []).append(v)
    body = ('<h1>動画インデックス</h1>'
            '<p class="lead">大学サッカーの試合映像・配信を公式ソースから探せるリンク集です。</p>')
    for cat, items in cats.items():
        cards = "".join(
            f'<div class="digest-card"><h3><a href="{escape(v["url"])}">{escape(v["title"])}</a></h3>'
            f'<p class="note">{escape(v["note"])}</p>'
            f'<p class="cat-line"><span class="cat">{escape(v["source"])}</span></p></div>'
            for v in items)
        body += f'<h2>{escape(cat)}</h2><div class="digest">{cards}</div>'
    write_page("videos",
               page(rel, "動画インデックス（試合映像・ライブ配信） | サッカーマニア", body, meta,
                    path="videos/",
                    desc="大学サッカーの試合映像・ライブ配信を公式ソースから探せるリンク集。"))


DASHBOARD_PATH = "dash-sm-ops"  # 非公開運用ダッシュボード（noindex・sitemap非掲載）


def build_dashboard(leagues, articles, meta):
    from datetime import datetime, timedelta
    rel = "../"
    today = related.today_jst()
    week_ago = (today - timedelta(days=7)).isoformat()

    total_teams = sum(len(lg["teams"]) for lg in leagues)
    total_matches = sum(len(lg["matches"]) for lg in leagues)
    total_played = sum(1 for lg in leagues for m in lg["matches"] if m["status"] == "played")
    recent_results = sum(1 for lg in leagues for m in lg["matches"]
                         if m["status"] == "played" and m["date"] and m["date"] >= week_ago)

    body = ('<h1>運営ダッシュボード</h1>'
            f'<p class="lead">サッカーマニアの定点観測。毎朝の自動更新で最新化されます。'
            f'ビルド: {today.isoformat()} / データ取得: {escape(meta["fetched_at"][:16].replace("T", " "))}</p>')

    body += ('<section><h2>サイト全体</h2><div class="stat-row">'
             f'<div class="stat"><span class="num">{len(_sitemap_paths)}</span>公開ページ</div>'
             f'<div class="stat"><span class="num">{len(leagues)}</span>カテゴリ</div>'
             f'<div class="stat"><span class="num">{total_teams}</span>チーム</div>'
             f'<div class="stat"><span class="num">{total_played}/{total_matches}</span>消化試合</div>'
             f'<div class="stat"><span class="num">{recent_results}</span>直近7日の結果</div>'
             '</div></section>')

    mfile = DATA / "metrics.json"
    if mfile.exists():
        mx = json.loads(mfile.read_text(encoding="utf-8"))
        ga = mx.get("ga", {})
        gsc = mx.get("gsc", {})
        body += (f'<section><h2>リリース後の実績（{escape(mx.get("release_date", ""))}〜）</h2>'
                 '<div class="stat-row">'
                 f'<div class="stat"><span class="num">{ga.get("total_users", "—")}</span>ユーザー</div>'
                 f'<div class="stat"><span class="num">{ga.get("total_pageviews", "—")}</span>ページビュー</div>'
                 f'<div class="stat"><span class="num">{gsc.get("total_clicks", "—")}</span>検索クリック</div>'
                 '</div>'
                 f'<p class="note">最終取得: {escape(mx.get("updated_at", ""))}</p></section>')
    else:
        body += ('<section><h2>リリース後の実績</h2>'
                 '<p class="note">GA4/Search Console 未連携。連携が完了すると数値が表示されます。</p></section>')

    rows = ""
    for lg in leagues:
        played = sum(1 for m in lg["matches"] if m["status"] == "played")
        total = len(lg["matches"])
        pct = round(played / total * 100) if total else 0
        upd = lg["meta"]["source_updated_at"] or "—"
        rows += (f'<tr><td><a href="{rel}{lg["code"]}/index.html">{escape(lg["label"])}</a></td>'
                 f'<td>{len(lg["teams"])}</td><td>{played}/{total}（{pct}%）</td>'
                 f'<td>{escape(upd)}</td></tr>')
    body += ('<section><h2>カテゴリ別の状況</h2>'
             '<div class="tbl"><table><thead><tr><th>カテゴリ</th><th>チーム</th>'
             '<th>消化試合</th><th>取得日</th></tr></thead>'
             f'<tbody>{rows}</tbody></table></div></section>')

    body += ('<section><h2>外部ツール（クリックで開く）</h2><ul>'
             '<li><a href="https://search.google.com/search-console">Search Console</a></li>'
             '<li><a href="https://analytics.google.com/">GA4</a></li>'
             '</ul></section>')

    write_page(DASHBOARD_PATH,
               page(rel, "運営ダッシュボード | サッカーマニア", body, meta,
                    path=f"{DASHBOARD_PATH}/", desc="運営用の内部ダッシュボード。",
                    sitemap=False))


# ---------------------------------------------------------------- misc output

def write_sitemap_and_robots(articles=(), initial_dates=None):
    """sitemap.xml を書く。lastmod は、ページの中身が変わった日（pipeline/lastmod.py の記録で決める）。"""
    paths = list(dict.fromkeys(_sitemap_paths))
    today = related.today_jst()
    fixed = {}
    for a in articles:
        d = lastmod.article_date(a, today)
        if d:
            fixed[f'articles/{a["slug"]}/'] = d
    dates, stats = lastmod.resolve_with_stats(
        SITE, paths, state_path=DATA / "lastmod.json", today=today, fixed_dates=fixed,
        initial_dates=initial_dates, baseline_url=SITE_BASE + "lastmod.json")
    print(lastmod.summary_line(stats))
    urls = "".join(
        f"<url><loc>{SITE_BASE}{p}</loc><lastmod>{dates[p]}</lastmod></url>"
        for p in paths)
    (SITE / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + urls + "</urlset>", encoding="utf-8")
    (SITE / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\n\nSitemap: {SITE_BASE}sitemap.xml\n", encoding="utf-8")


FAVICON = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<rect width="64" height="64" rx="14" fill="#071a33"/>
<rect x="10" y="40" width="44" height="8" rx="4" fill="#2aa5cf"/>
<text x="32" y="36" font-family="Arial, sans-serif" font-size="26" font-weight="bold"
 fill="#ffffff" text-anchor="middle">SM</text>
</svg>
"""

TERM_TIP_SCRIPT = """<script>
(function(){
 'use strict';
 var terms=[].slice.call(document.querySelectorAll('.term')); if(!terms.length)return;
 var mobile=matchMedia('(max-width:640px)');
 function place(t){
  var tip=t.querySelector('.term-tip'); if(!tip||mobile.matches)return;
  t.style.setProperty('--term-shift','0px');
  var r=tip.getBoundingClientRect(),w=document.documentElement.clientWidth,m=8,shift=0;
  if(r.right>w-m)shift=w-m-r.right; if(r.left+shift<m)shift=m-r.left;
  t.style.setProperty('--term-shift',shift+'px');
 }
 function close(t){t.classList.remove('is-open');t.setAttribute('aria-expanded','false');}
 function closeAll(except){terms.forEach(function(t){if(t!==except)close(t);});}
 function open(t){closeAll(t);t.classList.add('is-open');t.setAttribute('aria-expanded','true');place(t);}
 function toggle(t){t.classList.contains('is-open')?close(t):open(t);}
 terms.forEach(function(t){
  t.addEventListener('click',function(e){if(e.target.closest('.term-tip'))return;toggle(t);});
  t.addEventListener('keydown',function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();toggle(t);}});
  t.addEventListener('mouseenter',function(){place(t);});
  t.addEventListener('focus',function(){place(t);});
 });
 document.addEventListener('click',function(e){if(!e.target.closest('.term'))closeAll();});
 document.addEventListener('keydown',function(e){if(e.key==='Escape')closeAll();});
})();
</script>"""


STYLE = """
:root {
  --navy:#071a33; --navy-2:#1d3a63; --accent:#2aa5cf; --accent-dark:#1f7d9e;
  --accent-soft:#e4f4fa; --ink:#0f1f33; --sub:#5b6b7b; --line:#dfe5ec;
  --bg:#f8f8f6; --surface:#fff;
  --win:#15803d; --draw:#b45309; --loss:#b91c1c;
}
* { box-sizing:border-box; }
body { margin:0; font-family:"Hiragino Kaku Gothic ProN","Yu Gothic",Meiryo,sans-serif;
  color:var(--ink); background:var(--bg); line-height:1.7; }
a { color:var(--navy-2); }
a:hover { color:var(--accent-dark); }

.site-header { background:var(--surface); border-bottom:1px solid var(--line); }
.header-inner { max-width:960px; margin:0 auto; padding:.7rem 1rem .5rem;
  display:flex; flex-wrap:wrap; align-items:center; gap:.3rem 1.5rem; }
.brand { display:flex; align-items:baseline; gap:.5rem; font-weight:800;
  color:var(--navy); text-decoration:none; font-size:1.25rem; letter-spacing:.02em; }
.brand-tick { width:.55em; height:.55em; background:var(--accent);
  border-radius:2px; align-self:center; }
.brand-sub { font-size:.6rem; color:var(--accent); font-weight:700; letter-spacing:.15em;
  text-transform:uppercase; }
.global-nav { display:flex; gap:.2rem; overflow-x:auto; margin-left:auto; }
.global-nav a { color:var(--navy); text-decoration:none; font-size:.85rem; font-weight:600;
  padding:.35em .7em; border-radius:6px; white-space:nowrap;
  border-bottom:2px solid transparent; }
.global-nav a:hover { border-bottom-color:var(--accent); }

.league-nav { background:var(--navy); }
.league-nav-inner { max-width:960px; margin:0 auto; padding:.3rem 1rem;
  display:flex; gap:.15rem; align-items:center; overflow-x:auto; }
.league-nav .league-name { color:#fff; font-weight:700; font-size:.85rem;
  margin-right:.6rem; white-space:nowrap; }
.league-nav a { color:#d7e0ea; text-decoration:none; font-size:.8rem;
  padding:.3em .6em; border-radius:6px; white-space:nowrap; }
.league-nav a:hover { background:var(--accent); color:var(--navy); }

.hero { max-width:960px; margin:0 auto; padding:1.6rem 1rem 0; }
.hero-img { width:100%; height:auto; display:block; border-radius:12px; margin-bottom:1.1rem; }
.hero-text { padding-bottom:1.8rem; }
.hero-kicker { color:var(--accent); font-weight:700; font-size:.85rem;
  letter-spacing:.2em; text-transform:uppercase; margin:0 0 .4rem; }
.hero h1 { font-size:1.5rem; line-height:1.45; margin:0 0 .6rem; color:var(--navy);
  font-weight:900; }
.hero-sub { color:var(--sub); font-size:.85rem; margin:0; }

main { max-width:960px; margin:0 auto; padding:0 1rem 3rem; }
h1 { font-size:1.35rem; line-height:1.45; }
h2 { font-size:1.08rem; border-left:4px solid var(--accent); padding-left:.55em;
  margin-top:2.4em; color:var(--navy); }
h3 { font-size:.95rem; margin-top:1.6em; }

.tbl { overflow-x:auto; background:var(--surface); border:1px solid var(--line);
  border-radius:12px; box-shadow:0 1px 3px rgba(7,26,51,.06); }
table { width:100%; border-collapse:collapse; font-size:.85rem; }
th, td { border-bottom:1px solid var(--line); padding:.5em .7em; text-align:left;
  white-space:nowrap; }
tbody tr:last-child td { border-bottom:none; }
thead th { background:var(--navy); color:#fff; font-weight:600; font-size:.78rem; }
tbody tr:nth-child(even) { background:var(--bg); }
tbody tr:hover { background:var(--accent-soft); }
td.score { font-weight:700; color:var(--navy); }
td.venue { color:var(--sub); font-size:.78rem; max-width:16em; overflow:hidden;
  text-overflow:ellipsis; }
td.rank { font-weight:700; text-align:center; }
/* 全国大会ページの表: 日付・対戦・スコアをスマホの最初の画面に収める（対戦は折り返す） */
.tour th, .tour td { padding:.5em .45em; }
.tour td.when { white-space:nowrap; line-height:1.4; }
.tour td.vs { white-space:normal; min-width:9em; }
.tour td.score { white-space:normal; min-width:4.2em; }
.tour td.stage { white-space:normal; min-width:8em; }
.tour-st td:nth-child(2) { white-space:normal; min-width:7em; }
.cat { background:var(--accent-soft); color:var(--navy-2); font-size:.72rem; font-weight:700;
  padding:.15em .5em; border-radius:999px; }
table.detail th { background:#eef2f6; color:var(--ink); width:9em; white-space:normal; }
table.detail td { white-space:normal; }

.mk { font-weight:700; }
.mk-w { color:var(--win); }
.mk-d { color:var(--draw); }
.mk-l { color:var(--loss); }

.breadcrumb { font-size:.8rem; color:var(--sub); margin-top:1rem; }
.breadcrumb a { color:var(--sub); }
.lead { color:var(--sub); }
.note { color:var(--sub); font-size:.8rem; }
.contact-cta { margin:1.4rem 0 .6rem; padding:.55rem .8rem; border:1px solid var(--line); border-radius:6px; font-size:.8rem; color:var(--sub); }
.contact-cta a { margin-left:.5em; white-space:nowrap; }
.contact-offer { margin:1.2rem 0; padding:.7rem .9rem; border:1px solid var(--line); border-radius:6px; font-size:.9rem; }
.contact-offer h2 { font-size:1rem; margin:0 0 .4rem; }
.contact-offer p { margin:.3rem 0; }
.more { margin:.9rem 0 0; }
.cta { display:inline-block; background:var(--accent); color:var(--navy); font-weight:700;
  font-size:.85rem; text-decoration:none; padding:.5em 1.1em; border-radius:8px; }
.cta:hover { background:var(--accent-dark); color:#fff; }

.stat-row { display:flex; gap:.8rem; flex-wrap:wrap; }
.stat { background:var(--surface); border:1px solid var(--line); border-radius:12px;
  padding:.7rem 1.1rem; font-size:.75rem; color:var(--sub); min-width:100px;
  text-align:center; box-shadow:0 1px 3px rgba(7,26,51,.06); }
.stat .num { display:block; font-size:1.35rem; font-weight:800; color:var(--navy); }

.report { background:var(--surface); border:1px solid var(--line);
  border-left:4px solid var(--accent); border-radius:12px; padding:1rem 1.2rem;
  box-shadow:0 1px 3px rgba(7,26,51,.06); }

.digest { display:grid; grid-template-columns:repeat(auto-fill, minmax(260px, 1fr));
  gap:1rem; }
.digest-card { background:var(--surface); border:1px solid var(--line);
  border-radius:12px; padding:.9rem 1rem 1rem; box-shadow:0 1px 3px rgba(7,26,51,.06); }
.digest-card h3 { margin:.1em 0 .6em; }
.digest-card h3 a { text-decoration:none; color:var(--navy); }
.digest-card h3 a:hover { color:var(--accent-dark); }
.digest-card .tbl { border:none; box-shadow:none; }
.team-list { list-style:none; margin:0; padding:0; columns:2; font-size:.9rem; }
.team-list li { margin:.25em 0; break-inside:avoid; }

.sponsor p { margin:.5em 0; }
.standings-entry-row { margin:.8rem 0; }
.standings-entry-row p { margin:.3rem 0; }
.hoshitori-table td { text-align:center; line-height:1.5; }
.hoshitori-table th[scope="row"] { position:sticky; left:0; background:var(--surface); z-index:1; }
.hoshitori-table thead th:first-child { position:sticky; left:0; z-index:2; }
.hoshitori-table tbody tr:nth-child(even) th[scope="row"] { background:var(--bg); }
.hoshitori-table tbody tr:hover th[scope="row"] { background:var(--accent-soft); }
.standings-recent ul { margin:.3rem 0 .8rem; padding-left:1.2rem; }
.pr-badge { display:inline-block; background:#fef3c7; color:#92400e; font-size:.65rem;
  font-weight:700; padding:.15em .45em; border-radius:4px; margin-right:.5em;
  vertical-align:middle; letter-spacing:.02em; }
.cta-sub { background:var(--navy-2); color:#fff; font-size:.8rem; }
.cta-sub:hover { background:var(--navy); color:#fff; }

.support-section { margin-top:1.6rem; }
.support-cards { display:grid; grid-template-columns:repeat(auto-fill, minmax(240px, 1fr));
  gap:1rem; }
.support-card { background:var(--surface); border:1px solid var(--line);
  border-radius:12px; padding:1rem 1.1rem; box-shadow:0 1px 3px rgba(7,26,51,.06); }
.support-card h3 { margin:.1em 0 .5em; font-size:1rem; }
.support-card p { font-size:.85rem; color:var(--sub); }

.cta-band { background:var(--accent-soft); border:1px solid var(--line); border-left:4px solid var(--accent);
  border-radius:12px; padding:1rem 1.2rem; margin-top:2rem; }
.cta-band .cta-band-head { font-weight:700; margin:0 0 .7em; color:var(--ink); }

.shukatsu-cta-band { display:flex; flex-wrap:wrap; align-items:center; gap:.6rem 1.2rem;
  background:var(--navy); border-radius:12px; padding:1.1rem 1.3rem; margin-top:2rem; }
.shukatsu-cta-band-text { margin:0; font-size:.85rem; flex:1 1 220px; color:#fff; }
.shukatsu-banner{max-width:720px;margin:1.6rem auto 0}
.shukatsu-banner a{display:block;border-radius:8px}
.shukatsu-banner a:focus-visible{outline:3px solid #0a7f4f;outline-offset:3px}
.shukatsu-banner img{display:block;width:100%;height:auto;border-radius:8px}
.shukatsu-banner a:hover img{opacity:.92}
@media (max-width:600px){.shukatsu-banner{max-width:none}}
.pr-tag-light { display:inline-block; background:var(--accent); color:var(--navy); font-size:.65rem;
  font-weight:700; padding:.15em .5em; border-radius:4px; margin-right:.5em;
  vertical-align:middle; letter-spacing:.02em; }
.data-cta-band { padding:.8rem 1.1rem; margin:1.4rem 0 0; }
.data-cta-band .cta { max-width:100%; }
.related-reads .digest-card h3 { font-size:.9rem; }

.cat-line { font-size:.8rem; margin:.4rem 0; }
.article { background:var(--surface); border:1px solid var(--line); border-radius:12px;
  padding:1.4rem 1.6rem 1.6rem; box-shadow:0 1px 3px rgba(7,26,51,.06); }
.article h2 { margin-top:1.8em; }
.article h2:first-child { margin-top:.4em; }
.article li { margin:.3em 0; }

.site-footer { background:var(--navy); color:#9fb2c8; font-size:.75rem;
  margin-top:3rem; }
.footer-inner { max-width:960px; margin:0 auto; padding:1.4rem 1rem 2rem; }
.footer-brand { color:#fff; font-weight:800; font-size:.95rem; margin:0 0 .3rem; }
.footer-nav { display:flex; gap:1rem; margin:.2rem 0 .8rem; }
.footer-nav a { color:#c3d1e0; text-decoration:none; }
.site-footer a { color:#c3d1e0; }

.contact-form { max-width:32rem; margin-top:1.2rem; }
.form-row { margin-bottom:1.1rem; display:flex; flex-direction:column; gap:.35rem; }
.form-row label { font-weight:700; font-size:.85rem; color:var(--navy); }
.form-row .req { display:inline-block; margin-left:.4em; font-size:.68rem; font-weight:700;
  color:#fff; background:var(--accent-dark); border-radius:4px; padding:.05em .4em; vertical-align:middle; }
.form-row input, .form-row select, .form-row textarea {
  font:inherit; padding:.55em .7em; border:1px solid var(--line); border-radius:8px;
  background:var(--surface); color:var(--ink); width:100%; }
.form-row textarea { resize:vertical; }
.form-row input:focus, .form-row select:focus, .form-row textarea:focus {
  outline:2px solid var(--accent); outline-offset:1px; }
.hp-field { position:absolute; left:-9999px; top:-9999px; width:1px; height:1px; overflow:hidden; }
button.cta { border:none; font:inherit; cursor:pointer; }
button.cta:disabled { opacity:.55; cursor:default; }
.form-message { margin-top:1rem; font-weight:700; }
.form-message-ok { color:var(--win, #15803d); }
.form-message-error { color:var(--loss, #b91c1c); }

.sticky-cta { display:none; }
@media (max-width:767px) {
  body.has-sticky-cta { padding-bottom:4.6rem; }
  .sticky-cta { display:flex; align-items:center; gap:.6rem; position:fixed; left:0; right:0;
    bottom:0; z-index:100; background:var(--surface); border-top:1px solid var(--line);
    padding:.6rem .8rem; box-shadow:0 -2px 10px rgba(7,26,51,.14); }
  .sticky-cta .pr-badge { flex-shrink:0; margin-right:0; }
  .sticky-cta-text { flex:1; font-size:.75rem; font-weight:700; color:var(--ink); line-height:1.3; }
  .sticky-cta-btn { flex-shrink:0; padding:.5em .9em; font-size:.8rem; }
  .sticky-cta-close { flex-shrink:0; border:none; background:none; color:var(--sub);
    font-size:1.3rem; line-height:1; padding:.2em .35em; cursor:pointer; }
}

/* ---- 読者レベル配慮: 図・用語の自動説明・入門バッジ ---- */
.level-badge { display:inline-block; margin:0 0 10px; padding:3px 12px; border-radius:999px;
  background:var(--accent-soft); color:var(--accent-dark); border:1px solid var(--accent);
  font-size:.75rem; font-weight:800; letter-spacing:.04em; }
.article figure.diagram { margin:1.4em auto; text-align:center; }
.article figure.diagram img { max-width:100%; height:auto; display:block; margin:0 auto;
  border:1px solid var(--line); border-radius:6px; background:#fff; }
.article figure.diagram figcaption { margin-top:6px; font-size:.78rem; color:var(--sub); line-height:1.6; }
.term { position:relative; border-bottom:1px dotted var(--accent-dark); color:inherit; cursor:help; text-decoration:none; }
.term:hover, .term.is-open { background:var(--accent-soft); }
.term:focus-visible { outline:2px solid var(--accent-dark); outline-offset:2px; }
.term-tip { display:none; position:absolute; z-index:1000; left:var(--term-shift,0); top:calc(100% + 6px);
  width:min(300px,calc(100vw - 24px)); padding:10px 12px; background:var(--surface); color:var(--ink);
  border:1px solid var(--line); border-radius:8px; box-shadow:0 6px 20px rgba(7,26,51,.18);
  font-size:.82rem; font-weight:400; line-height:1.7; text-align:left; cursor:auto; }
.term-tip img { display:block; max-width:100%; height:auto; margin-top:8px; border:1px solid var(--line); border-radius:4px; }
.term-more { display:block; margin-top:8px; font-size:.75rem; font-weight:700; color:var(--accent-dark); text-decoration:underline; }
.term.is-open > .term-tip { display:block; }
@media (hover:hover) { .term:hover > .term-tip, .term:focus-visible > .term-tip { display:block; } }
@media (max-width:640px) {
  .term { position:static; }
  .term-tip { position:fixed; left:12px; right:12px; top:auto; bottom:62px; width:auto; max-height:50vh;
    overflow:auto; z-index:1000; font-size:.9rem; }
}
.gloss-fig { display:block; max-width:260px; width:100%; height:auto; margin-top:8px;
  border:1px solid var(--line); border-radius:4px; background:#fff; }
tr[id^="term-"] { scroll-margin-top:80px; }
tr[id^="term-"]:target { background:var(--accent-soft); }
"""


def main():
    initial_dates = lastmod.read_sitemap_dates(SITE / "sitemap.xml", SITE_BASE)
    if SITE.exists():
        shutil.rmtree(SITE)
    SITE.mkdir(parents=True)
    _sitemap_paths.clear()

    leagues = load_leagues()
    articles = load_articles()
    if not leagues:
        raise SystemExit("リーグデータがありません（pipeline/fetch_all.pyを先に実行）")
    global_meta = dict(leagues[0]["meta"])
    global_meta["fetched_at"] = max(lg["meta"]["fetched_at"] for lg in leagues)
    global_meta["source_updated_at"] = max(lg["meta"]["source_updated_at"] for lg in leagues)
    seen_sources: dict[str, str] = {}
    for lg in leagues:
        seen_sources.setdefault(lg["meta"]["source"], lg["meta"]["source_url"])
    global_meta["sources"] = [{"label": k, "url": v} for k, v in seen_sources.items()]

    (SITE / "style.css").write_text(STYLE, encoding="utf-8")
    (SITE / "assets").mkdir()
    (SITE / "assets" / "favicon.svg").write_text(FAVICON, encoding="utf-8")
    if ASSETS.exists():
        for f in ASSETS.iterdir():
            if f.is_dir():
                shutil.copytree(f, SITE / "assets" / f.name)
            else:
                shutil.copy(f, SITE / "assets" / f.name)

    load_tournaments(leagues)
    _standings_leagues[:] = list(leagues)
    build_portal(leagues, articles, global_meta)
    for lg in leagues:
        build_league(lg, articles)
    build_tournaments(articles, global_meta)
    build_articles(articles, global_meta)
    build_videos(global_meta)
    build_glossary(global_meta)
    build_contact(global_meta)
    build_dashboard(leagues, articles, global_meta)
    postprocess.run(SITE, site_base=SITE_BASE)
    write_sitemap_and_robots(articles, initial_dates)
    if articles:
        print(related.report(articles))

    print(f"OK: {len(_sitemap_paths)} pages ({len(leagues)} leagues) in {SITE}")


if __name__ == "__main__":
    main()
