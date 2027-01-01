# -*- coding: utf-8 -*-
"""関東大学サッカー連盟公式サイト（jufa-kanto.jp）から大学サッカーの日程・結果を取得し、
data/leagues/<code>/ に正規化JSONとして保存する。

データ出典: 関東大学サッカー連盟 (https://www.jufa-kanto.jp/)
対象: JR東日本カップ2026 第100回関東大学サッカーリーグ戦 1部・2部（3部以下は対象外）。

【重要】football-system.jp は使用しない
関東の結果配信は football-system.jp という外部システム（robots.txtで全クローラー拒否）に
委譲されている経路があるが、本スクリプトはそちらには一切アクセスしない（iframe埋め込みの
先も辿らない）。使用するのは連盟公式サイト自身が /{年}_league_report/ 配下に自前HTMLで
公開している「節別マッチレポート」ページのみ。jufa-kanto.jpのrobots.txtは
`User-agent: * / Allow: /` でクロール許可されていることを確認済み。

節の一覧は `/{年}_league_report/` のインデックスページ（サイドバーのツリーメニュー）内の
リンクを列挙して取得する（sec_NN〜sec_30等への総当たりは行わない）。通常節 sec_NN と、
延期分の消化試合をまとめた sec_NNex の両方が存在する。

各節ページ本文の「全試合結果と得点者」見出し以降に
  チームA　◯(前半◯-◯)◯　チームB<br />　得点者)...
の形式で試合結果が列挙されている（得点者情報は本パイプラインのデータモデルでは扱わない
ため破棄する）。得失点差の計算に必要なスコアと日付のみを抽出する。

【書式ゆれ】
- チーム名: 通常「○○大学」だが「桐蔭横浜大」のように「大学」が「大」に省略される回が
  まれにあり、そのままだと同一チームが別チーム扱いになり順位集計が壊れる。
  `normalize_team_name` で「大学」で終わらない「大」終わりの名前は「学」を補って統一する。
  また1部第8節レポートには「駒澤学大」という誤字（「学」「大」の順序が入れ替わっている）
  があり、これは汎用ルールでは救えないため `TEAM_NAME_ALIASES` に個別登録している。
- 得点者見出し: 「得点者)」（半角丸カッコ）と「得点者）」（全角丸カッコ）が混在する。
  スコア抽出では見出しより前の文字列だけを使うため実害はない。
- 開催日: 通常節は本文冒頭〜レポート本文の紹介文に開催日が書かれているが、書き方の
  ゆれが大きい。「5月9日(土)に全6試合が行われた」（1日・全試合共通）だけでなく、
  「5月16日(土)に4試合、17日(日)に2試合が行われた」（1節が2日に分割）、
  「4月11日(土)に行われた4試合のうち」（語順が逆）、「翌5日には4試合が行われた」
  （月省略・相対表記）、「4月4日(土)に開幕した」（試合数の言及なし）などが混在する。
  さらに次節の予告文（例:「次節は5月9日(土)に全6試合が行われる」＝未来形）が同じ節の
  本文中に登場することがあり、日付だけを機械的に拾うと次節の日付を誤って混入してしまう。
  そのため「行われた」「開幕した」を含む文（＝過去形＝実際に消化された試合の告知）だけを
  対象に日付と試合数を抽出し、「行われる」（未来形）の文は無視する
  （`extract_date_counts` 参照）。1節に複数日付が見つかり、かつ各日付の試合数の合計が
  その節の試合数と一致する場合のみ、試合結果一覧の並び順（=速報が届いた順）に沿って
  日付ごとに按分する（この場合 note に按分である旨を残す）。試合数が数え合わず日付を
  一意に決められない場合は日付を `null` にする（スコアは正しく取得できる。note欄に理由）。
  延期分ページ（sec_NNex）は `<p><strong>■7月11日(土)</strong></p>` の形式で試合結果の
  直前に日付見出しが入ることが多く、これがある場合はそちらを優先して個別に日付を割り当てる
  （延期分ページでも1試合のみで見出しがないパターンがあり、その場合は上記の紹介文方式で
  代替する）。
- 会場: 節レポートには試合ごとの会場情報が掲載されていないため "非公開" とする。

順位表は連盟サイト上では画像（JPEG）としてのみ公開されており構造化データが取れないため、
common.compute_standings で試合結果から自前集計する（勝点3・分1・敗0、得失点差順）。

このレポートに掲載されるのは消化済み試合のみ。未消化カードの将来日程は掲載されないため、
本スクリプトも将来日程の先取りはしない（節が公開され次第、日次Actionsで自動反映される）。

【公式ニュース（結果）の取り込みと突き合わせ】
連盟サイトのニュース（/news/）には、節ごとの「【結果】…リーグ戦 第N節」記事がある。レポートが
未掲載の節（最終節など）の結果がここにあるため、取得元に加える（`fetch_news_articles`）。
読んだ記事は data/leagues/_cache/kanto-news-<年>.json に保存し、2回目からは未読の記事だけを取りにいく。
レポートとニュースは「ホーム・アウェイ・スコア」で突き合わせる（`reconcile_with_news`）。
- ニュースにだけある試合は追加する。
- 日付の無い試合には、ニュースの日付（本文の節見出し、無ければ掲載日）を入れる。
- 同じカードでスコアが食い違うときはレポート側を残して警告を出す。
さらにレポートの掲載ミスを次の規則で整理する。
- 規則1: ホーム・アウェイ・スコア・前後半・得点者がすべて同じ行が別の節にもあれば、あとの節の行を捨てる。
- 規則2: 1つの節の中で同じチームが2回出たら、公式ニュースに無いほうを捨てる。
- 規則3: 同じ向き・同じスコアで日付なしと日付ありが並んだら1試合として扱い、日付ありを残す。
公式ニュースに全試合終了の記事（最終順位つき）があれば season_complete を立て、順位を最終順位と照合する。
試合数が足りない組（missing_legs）は、足さずに meta.json に記録し、ページ側で注記する。
"""
import html as html_lib
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

from common import fetch, compute_standings, build_teams, shrink_reason
from team_slugs import slug_for

BASE = "https://www.jufa-kanto.jp"
CURRENT_SEASON = 2026
DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "leagues"
REPORT_INDEX = f"{BASE}/{CURRENT_SEASON}_league_report/"

# (部) -> (リーグコード, 表示名)
DIVISIONS = {
    1: ("kanto-1-2026", "JR東日本カップ2026 第100回関東大学サッカーリーグ戦1部"),
    2: ("kanto-2-2026", "JR東日本カップ2026 第100回関東大学サッカーリーグ戦2部"),
}

SEC_LINK_RE = re.compile(
    r'href="(/' + str(CURRENT_SEASON) + r'_league_report/div([12])/sec_[0-9a-z]+)/"')
SECTION_RE = re.compile(r"全試合結果と得点者(.*?)<style", re.DOTALL)
P_RE = re.compile(r"<p>(.*?)</p>", re.DOTALL)
BR_RE = re.compile(r"<br\s*/?>")
DATE_HEADER_RE = re.compile(r"<strong>■(\d{1,2})月(\d{1,2})日")
SCORER_HEAD_RE = re.compile(r"得\s*点\s*者")
MATCH_RE = re.compile(
    r"^\s*(?P<home>.+?)\s*(?P<hs>\d+)\((?P<h1>\d+)-(?P<h2>\d+)\)(?P<as_>\d+)\s*(?P<away>.+?)\s*$")

# 「N月N日(土)」「N日(日)」（月省略、直前の月を継承）の日付そのものを検出する
# （試合数の有無は問わない。1節1日付だけの節ならこれだけで確定できる）。
DATE_ONLY_RE = re.compile(r"(?:(\d{1,2})月)?(\d{1,2})日(?:[\(（][^)）]{1,6}[\)）])?")
# 「N月N日(土)に…M試合」「N月N日(土)に行われたM試合」を語順ゆれ込みで拾う
# （間の助詞・"行われた"・"全"・大会正式名称の挿入等、最大18文字までの揺れを許容）。
DATE_COUNT_RE = re.compile(
    r"(?:(\d{1,2})月)?(\d{1,2})日(?:[\(（][^)）]{1,6}[\)）])?.{0,18}?(\d+)試合")

MULTI_DATE_NOTE = "日程未定（節内に複数の開催日があり個別試合日を特定できず。詳細は連盟サイト参照）"
SPLIT_DATE_NOTE = "開催日は本文の試合数表記から推定（節内に複数の開催日あり）"


def strip_tags(s: str) -> str:
    s = re.sub(r"<[^>]+>", "", s or "")
    return html_lib.unescape(s)


# 個別の誤字・表記ゆれ（自動補正ルールでは救えないもの）。
# 「駒澤学大」は1部第8節レポートの誤字（正しくは「駒澤大学」。「学」「大」の順序が
# 入れ替わっている）。汎用ルールで「学」を補うと「駒澤学大学」になってしまうため
# 個別に登録する。
TEAM_NAME_ALIASES = {
    "駒澤学大": "駒澤大学",
}


def normalize_team_name(name: str) -> str:
    """「桐蔭横浜大」のような「大学」の省略表記を「桐蔭横浜大学」に統一する。
    これをしないと同一チームが表記ゆれで2チーム扱いになり順位集計が壊れる。"""
    name = name.strip()
    if name in TEAM_NAME_ALIASES:
        return TEAM_NAME_ALIASES[name]
    if name.endswith("大") and not name.endswith("大学"):
        name = name + "学"
    return name


def season_date_iso(month: int, day: int, year: int = CURRENT_SEASON) -> str | None:
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def list_section_urls(div: int) -> list[str]:
    html = fetch(REPORT_INDEX)
    urls = []
    for path, d in SEC_LINK_RE.findall(html):
        if int(d) == div:
            urls.append(BASE + path + "/")
    return list(dict.fromkeys(urls))  # 出現順を保ったまま重複除去


def extract_date_counts(intro_html: str, n_matches: int) -> tuple[list[tuple[int, int]], list[int] | None]:
    """節ページ冒頭〜レポート本文（「全試合結果と得点者」より前）から、実際に消化された
    試合の開催日を抽出する。「行われた/行われ、/開幕した」を含む文（過去形・過去の出来事の
    説明）だけを対象にし、次節の予告文（「…に行われる」＝未来形）は否定先読みで除外する。

    戻り値: (出現順の日付リスト, 日付ごとの試合数リスト)。
    日付は「N月N日」の言及があれば試合数の有無に関わらず検出する（1節1日付の節は
    これだけで確定できる）。1節に複数日付がある場合は、さらに「N日にM試合」の形で
    試合数まで確認でき、かつ合計がn_matchesと一致した場合のみ試合数リストを返す
    （一致しなければNoneとし、呼び出し側はdate=nullにフォールバックする）。"""
    plain = strip_tags(intro_html).replace("　", " ")
    order: list[tuple[int, int]] = []
    counts: dict[tuple[int, int], int] = {}
    last_month = None
    for sentence in re.split("。", plain):
        if not re.search(r"行われ(?!る)|開幕した", sentence):
            continue  # 未来形（次節予告）などは対象外
        for m in DATE_ONLY_RE.finditer(sentence):
            month = int(m.group(1)) if m.group(1) else last_month
            if month is None:
                continue
            last_month = month
            key = (month, int(m.group(2)))
            if key not in order:
                order.append(key)
        for m in DATE_COUNT_RE.finditer(sentence):
            month = int(m.group(1)) if m.group(1) else last_month
            if month is None:
                continue
            key = (month, int(m.group(2)))
            counts[key] = int(m.group(3))
    if not order:
        return [], None
    if len(counts) == len(order) and sum(counts.values()) == n_matches:
        return order, [counts[k] for k in order]
    return order, None


def parse_section(html: str, category_label: str, url: str) -> list[dict]:
    sec_m = SECTION_RE.search(html)
    if not sec_m:
        print(f"[warn] 「全試合結果と得点者」セクションが見つからない: {url}", file=sys.stderr)
        return []
    section_html = sec_m.group(1)
    intro_html = html[: sec_m.start()]
    has_headers = bool(DATE_HEADER_RE.search(section_html))

    # 1st pass: 見出し（■日付）と試合行を出現順に集める（日付割り当てはまだしない）
    raw: list[tuple[str, object]] = []
    for p_html in P_RE.findall(section_html):
        dm = DATE_HEADER_RE.search(p_html)
        if dm:
            raw.append(("header", (int(dm.group(1)), int(dm.group(2)))))
            continue
        text = strip_tags(BR_RE.sub("\n", p_html))
        head, *rest = SCORER_HEAD_RE.split(text, maxsplit=1)
        scorers = re.sub(r"\s+", "", rest[0]) if rest else ""
        line = head.replace("　", " ").strip()
        if not line:
            continue
        mm = MATCH_RE.match(line)
        if not mm:
            print(f"[warn] パース失敗（書式ゆれの可能性）: {url} : {line!r}", file=sys.stderr)
            continue
        home = normalize_team_name(mm.group("home"))
        away = normalize_team_name(mm.group("away"))
        if not home or not away:
            continue
        raw.append(("match", (home, away, int(mm.group("hs")), int(mm.group("as_")),
                              (int(mm.group("h1")), int(mm.group("h2"))), scorers)))

    match_payloads = [p for k, p in raw if k == "match"]
    n_matches = len(match_payloads)

    # 2nd pass: 各試合に日付・note を割り当てる
    if has_headers:
        dated: list[tuple[str | None, tuple, str]] = []
        current_date = None
        for kind, payload in raw:
            if kind == "header":
                current_date = season_date_iso(*payload)
            else:
                dated.append((current_date, payload, ""))
    else:
        dates, counts = extract_date_counts(intro_html, n_matches)
        if len(dates) == 1:
            d_iso = season_date_iso(*dates[0])
            dated = [(d_iso, p, "") for p in match_payloads]
        elif len(dates) >= 2 and counts is not None:
            print(f"[info] 節内2日程を試合数表記から按分: {url} "
                  f"{list(zip(dates, counts))}", file=sys.stderr)
            dated = []
            idx = 0
            for (month, day), c in zip(dates, counts):
                d_iso = season_date_iso(month, day)
                for _ in range(c):
                    dated.append((d_iso, match_payloads[idx], SPLIT_DATE_NOTE))
                    idx += 1
        else:
            if dates:
                print(f"[warn] 1節に複数日程が混在し試合数が数え合わない"
                      f"（個別試合日を特定できずdate=nullにします）: {url} dates={dates}",
                      file=sys.stderr)
            else:
                print(f"[warn] 開催日を紹介文から抽出できず（date=nullにします）: {url}",
                      file=sys.stderr)
            dated = [(None, p, MULTI_DATE_NOTE) for p in match_payloads]

    matches = []
    for d_iso, (home, away, hs, as_, half, scorers), note in dated:
        matches.append({
            "id": f"{d_iso or 'tbd'}-{slug_for(home)}-vs-{slug_for(away)}",
            "date": d_iso,
            "time": "未定",
            "category": category_label,
            "home": home,
            "away": away,
            "home_slug": slug_for(home),
            "away_slug": slug_for(away),
            "venue": "非公開",
            "status": "played",
            "home_score": hs,
            "away_score": as_,
            "note": note,
            "_raw": {"half": half, "scorers": scorers},
        })
    return matches


# ---------------------------------------------------------------- 公式ニュースの結果（取得元の追加）

NEWS_INDEX = f"{BASE}/news/"
NEWS_DETAIL = f"{BASE}/news/detail/{{id}}/"
NEWS_CACHE = DATA_DIR / "_cache" / f"kanto-news-{CURRENT_SEASON}.json"
NEWS_MAX_PAGES = 40

NEWS_ITEM_RE = re.compile(r'<li class="newsCardList02_item">(.*?)</li><!-- /\.newsCardList02_item -->', re.S)
NEWS_LINK_RE = re.compile(
    r'<a href="/news/detail/(\d+)[^"]*"[^>]*class="newsCardList02_title">\s*<span>(?:<u>)?(.*?)(?:</u>)?</span>', re.S)
NEWS_DATE_RE = re.compile(r'<time class="(?:newsCardList02_date|pageHeader02_date)">(\d{4})/(\d{2})/(\d{2})</time>')
NEWS_BODY_RE = re.compile(r'<div class="postArticle">(.*?)</div><!-- /\.postArticle -->', re.S)
NEWS_DIV_MARK_RE = re.compile(r"【([123])部リーグ】")   # 全角数字は FULLWIDTH_DIGITS で半角にしてから探す
FULLWIDTH_DIGITS = str.maketrans("０１２３４５６７８９", "0123456789")
NEWS_DAY_HEADER_RE = re.compile(r"[■◾◼▪●◆]️?\s*第\d+節[\s　]*(\d{1,2})月(\d{1,2})日")

# 公式ニュースの略称 → 正式名（公式ニュース・得点者欄で確認できたもの）
TEAM_ABBREVIATIONS = {
    "日体大": "日本体育大学", "桐蔭大": "桐蔭横浜大学", "法大": "法政大学", "駒大": "駒澤大学",
    "中大": "中央大学", "明大": "明治大学", "早大": "早稲田大学", "日大": "日本大学",
    "国士大": "国士舘大学", "産能大": "産業能率大学", "関東大": "関東学院大学", "東国大": "東京国際大学",
    "明学大": "明治学院大学", "拓大": "拓殖大学", "慶大": "慶應義塾大学", "神大": "神奈川大学",
    "専大": "専修大学", "流経大": "流通経済大学",
}


def is_league_news_title(title: str) -> bool:
    """リーグ戦（1部・2部・3部をまとめた結果）の「【結果】」記事の題名か。参入戦・プレーオフ・他大会は対象外。"""
    return ("【結果】" in title and f"JR東日本カップ{CURRENT_SEASON}" in title
            and "関東大学サッカーリーグ戦" in title)


def parse_news_list(html: str) -> list[dict]:
    """ニュース一覧の1ページから、記事番号と題名を取り出す。"""
    items = []
    for block in NEWS_ITEM_RE.findall(html):
        m = NEWS_LINK_RE.search(block)
        if m:
            items.append({"id": m.group(1), "title": strip_tags(m.group(2)).strip()})
    return items


def parse_news_article(html: str) -> dict | None:
    """記事ページから、掲載日（YYYY-MM-DD）と本文（改行つきの文字列）を取り出す。"""
    body = NEWS_BODY_RE.search(html)
    if not body:
        return None
    text = re.sub(r"<br\s*/?>|</p>|</div>", "\n", body.group(1))
    text = strip_tags(text).replace("\xa0", " ")
    text = re.sub(r"[ \t]+\n", "\n", text)
    dm = NEWS_DATE_RE.search(html)
    posted = f"{dm.group(1)}-{dm.group(2)}-{dm.group(3)}" if dm else None
    return {"date": posted, "text": text}


def load_news_cache() -> dict:
    try:
        data = json.loads(NEWS_CACHE.read_text(encoding="utf-8"))
        if data.get("version") == 1 and isinstance(data.get("articles"), dict):
            return data
    except (OSError, ValueError):
        pass
    return {"version": 1, "articles": {}}


def save_news_cache(cache: dict) -> None:
    NEWS_CACHE.parent.mkdir(parents=True, exist_ok=True)
    NEWS_CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")


def fetch_news_articles() -> dict[str, dict]:
    """リーグ戦の結果ニュースを 記事番号 -> {date, title, text} で返す。
    読んだ記事は data/leagues/_cache/ に保存し、2回目からは未読の記事だけを取りにいく。
    一覧は新しい順に読み、すでに読んだ記事に当たったページで止める（初回は節の開始前まで）。
    取得に失敗したら、読めた分（と保存済みの分）だけを返す。"""
    cache = load_news_cache()
    articles: dict = cache["articles"]
    had_cache = bool(articles)
    candidates: list[dict] = []
    try:
        for page_no in range(1, NEWS_MAX_PAGES + 1):
            items = parse_news_list(fetch(f"{NEWS_INDEX}?page={page_no}"))
            if not items:
                break
            hits = [i for i in items if is_league_news_title(i["title"])]
            candidates.extend(hits)
            if had_cache and any(i["id"] in articles for i in hits):
                break
    except Exception as e:
        print(f"[warn] 公式ニュース一覧の取得に失敗しました（{e}）。保存済みの記事だけを使います", file=sys.stderr)
    new = [i for i in candidates if i["id"] not in articles]
    for item in new:
        try:
            art = parse_news_article(fetch(NEWS_DETAIL.format(id=item["id"])))
        except Exception as e:
            print(f"[warn] 公式ニュース {item['id']} の取得に失敗しました（{e}）", file=sys.stderr)
            continue
        if art is None or not art["date"]:
            print(f"[warn] 公式ニュース {item['id']} の本文または掲載日が読めません", file=sys.stderr)
            continue
        articles[item["id"]] = {"date": art["date"], "title": item["title"], "text": art["text"]}
    if new:
        save_news_cache(cache)
    print(f"  公式ニュース: 結果記事{len(articles)}本（今回の取得{len(new)}本）")
    return articles


def team_name_variants(team: str) -> set[str]:
    """公式ニュースで使われうる呼び方（正式名・「大学」を「大」にした形・略称）。"""
    names = {team}
    if team.endswith("大学"):
        names.add(team[:-1])
    names.update(k for k, v in TEAM_ABBREVIATIONS.items() if v == team)
    if team == "駒澤大学":
        names.add("駒澤学大")
    return names


def news_match_re(teams: set[str]) -> tuple[re.Pattern, dict[str, str]]:
    """部の所属チームの名前だけを探す「チーム名 数(数-数)数 チーム名」の正規表現と、呼び名→正式名の表。"""
    lookup = {}
    for t in teams:
        for n in team_name_variants(t):
            lookup[n] = t
    alt = "|".join(re.escape(n) for n in sorted(lookup, key=len, reverse=True))
    pat = re.compile(
        rf"(?P<home>{alt})\s*(?P<hs>\d+)\s*[(（]\s*(?P<h1>\d+)\s*[-－ー]\s*(?P<h2>\d+)\s*[)）]\s*(?P<as_>\d+)\s*(?P<away>{alt})")
    return pat, lookup


def division_spans(text: str) -> dict[int, list[tuple[int, int]]]:
    """本文のうち「【N部リーグ】」から次の見出しまでの範囲（部ごと）。"""
    marks = list(NEWS_DIV_MARK_RE.finditer(text.translate(FULLWIDTH_DIGITS)))
    spans: dict[int, list[tuple[int, int]]] = {}
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        spans.setdefault(int(m.group(1)), []).append((m.end(), end))
    return spans


def parse_news_results(text: str, posted: str, teams_by_div: dict[int, set[str]]) -> dict[int, list[dict]]:
    """結果ニュース1本の本文から、部ごとの試合（ホーム・アウェイ・スコア・日付）を取り出す。
    日付は「◾️第4節 4月26日(日)」の見出しがあればその日、無ければ掲載日。"""
    headers = [(m.start(), int(m.group(1)), int(m.group(2))) for m in NEWS_DAY_HEADER_RE.finditer(text)]
    out: dict[int, list[dict]] = {}
    for div, spans in division_spans(text).items():
        teams = teams_by_div.get(div)
        if not teams:
            continue
        pat, lookup = news_match_re(teams)
        for start, end in spans:
            for m in pat.finditer(text, start, end):
                home, away = lookup[m.group("home")], lookup[m.group("away")]
                if home == away:
                    continue
                d_iso = posted
                before = [h for h in headers if h[0] < m.start()]
                if before:
                    d_iso = season_date_iso(before[-1][1], before[-1][2]) or posted
                out.setdefault(div, []).append({
                    "home": home, "away": away, "home_score": int(m.group("hs")),
                    "away_score": int(m.group("as_")), "date": d_iso,
                    "half": (int(m.group("h1")), int(m.group("h2")))})
    return out


def news_results_by_division(articles: dict[str, dict], teams_by_div: dict[int, set[str]]) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {}
    for art_id in sorted(articles, key=int):
        art = articles[art_id]
        parsed = parse_news_results(art["text"], art["date"], teams_by_div)
        spans = division_spans(art["text"])
        if not parsed and (1 in spans or 2 in spans):
            print(f"[warn] 公式ニュース {art_id}: 試合を1件も拾えませんでした（書式が変わった可能性）", file=sys.stderr)
        for div, ms in parsed.items():
            for m in ms:
                m["article"] = art_id
            out.setdefault(div, []).extend(ms)
    return out


OFFICIAL_RANK_RE = re.compile(r"^(優勝|準優勝|第(\d+)位)[:：]\s*([^(（\s]+)", re.M)


def official_final_order(articles: dict[str, dict], div: int) -> list[str]:
    """全試合終了を知らせる記事にある最終順位（部ごと）。見つからなければ空。"""
    for art_id in sorted(articles, key=int, reverse=True):
        text = articles[art_id]["text"]
        if "全試合終了" not in text:
            continue
        m = re.search(rf"(?m)^{div}部リーグ\s*\n(.*?)(?=^\s*[123]部リーグ\s*$|^\s*$|\Z)", text, re.S)
        if not m:
            continue
        names = [normalize_team_name(r.group(3)) for r in OFFICIAL_RANK_RE.finditer(m.group(1))]
        if names:
            return names
    return []


# ---------------------------------------------------------------- 重複・欠けの整理

def section_order_key(url: str) -> tuple[int, int, str]:
    """節の並び（通常節の番号順、延期分 sec_NNex は同じ番号の通常節のあと）。"""
    name = url.rstrip("/").rsplit("/", 1)[-1]
    m = re.match(r"sec_(\d+)(.*)$", name)
    return (int(m.group(1)), 1 if m.group(2) else 0, name) if m else (10 ** 6, 0, name)


def _row_key(m: dict) -> tuple:
    return (m["home"], m["away"], m["home_score"], m["away_score"])


def drop_repeated_rows(matches: list[dict], label: str) -> list[dict]:
    """規則1: ホーム・アウェイ・スコア・前後半・得点者がすべて同じ行が別の節にもあれば、あとの節の行を捨てる。
    公式の節ページに、別の節の結果一覧が重ねて載っていることがある。"""
    seen: dict[tuple, dict] = {}
    out = []
    for m in matches:
        raw = m["_raw"]
        sig = _row_key(m) + (raw["half"], raw["scorers"])
        first = seen.get(sig)
        if first is not None and first["_sec"] != m["_sec"]:
            print(f"[warn] {label}: 別の節と同じ行を重複として捨てました: "
                  f"{m['home']} {m['home_score']}-{m['away_score']} {m['away']}"
                  f"（{m['_sec'].rstrip('/').rsplit('/', 1)[-1]}。先に読んだのは"
                  f" {first['_sec'].rstrip('/').rsplit('/', 1)[-1]}）", file=sys.stderr)
            continue
        seen.setdefault(sig, m)
        out.append(m)
    return out


def drop_unconfirmed_in_section(matches: list[dict], news: list[dict], label: str) -> list[dict]:
    """規則2: 1つの節の中で同じチームが2回出たら、公式ニュースにある試合を残し、無いほうを捨てる。
    （ニュースで確かめられる試合が1つも無いときは何も捨てない。）"""
    news_keys = {_row_key(n) for n in news}
    drop: set[int] = set()
    by_sec: dict[str, list[dict]] = {}
    for m in matches:
        by_sec.setdefault(m["_sec"], []).append(m)
    for ms in by_sec.values():
        appear: dict[str, list[dict]] = {}
        for m in ms:
            for t in (m["home"], m["away"]):
                appear.setdefault(t, []).append(m)
        for t, group in appear.items():
            if len(group) < 2:
                continue
            confirmed = [m for m in group if _row_key(m) in news_keys]
            if confirmed and len(confirmed) < len(group):
                for m in group:
                    if _row_key(m) not in news_keys:
                        drop.add(id(m))
    out = []
    for m in matches:
        if id(m) in drop:
            print(f"[warn] {label}: 同じ節に同じチームが2回あり、公式ニュースに無いほうを捨てました: "
                  f"{m['home']} {m['home_score']}-{m['away_score']} {m['away']}", file=sys.stderr)
            continue
        out.append(m)
    return out


def merge_undated_twins(matches: list[dict], label: str) -> list[dict]:
    """規則3: 同じ向き・同じスコアで「日付なし」と「日付あり」が並んでいたら1試合として扱い、日付ありを残す。"""
    dated = {_row_key(m) for m in matches if m["date"]}
    out = []
    for m in matches:
        if not m["date"] and _row_key(m) in dated:
            print(f"[warn] {label}: 日付なしと日付ありの同じ試合を1つにしました: "
                  f"{m['home']} {m['home_score']}-{m['away_score']} {m['away']}", file=sys.stderr)
            continue
        out.append(m)
    return out


def make_match(label: str, home: str, away: str, hs: int, as_: int, d_iso: str | None, note: str = "") -> dict:
    return {
        "id": f"{d_iso or 'tbd'}-{slug_for(home)}-vs-{slug_for(away)}",
        "date": d_iso,
        "time": "未定",
        "category": label,
        "home": home,
        "away": away,
        "home_slug": slug_for(home),
        "away_slug": slug_for(away),
        "venue": "非公開",
        "status": "played",
        "home_score": hs,
        "away_score": as_,
        "note": note,
    }


def reconcile_with_news(matches: list[dict], news: list[dict], label: str) -> list[dict]:
    """突き合わせ: ニュースにだけある試合は足し、日付の無い試合にはニュースの日付を入れる。
    レポートにだけあってニュースに無い試合は、そのまま残して警告を出す。"""
    out = list(matches)
    pool: dict[tuple, list[dict]] = {}
    for m in out:
        pool.setdefault(_row_key(m), []).append(m)
    added = filled = conflicts = 0
    for n in news:
        cands = pool.get(_row_key(n), [])
        if cands:
            m = cands.pop(0)
            if not m["date"] and n["date"]:
                m["date"] = n["date"]
                m["note"] = ""
                m["id"] = f"{m['date']}-{m['home_slug']}-vs-{m['away_slug']}"
                filled += 1
            m["_news"] = True
        elif any(m["home"] == n["home"] and m["away"] == n["away"] for m in out):
            # 同じ向きの同じカードがレポートにあってスコアだけ違う。どちらかの誤記なので、レポート側を残す
            conflicts += 1
            theirs = next(m for m in out if m["home"] == n["home"] and m["away"] == n["away"])
            theirs["_news"] = True
            print(f"[warn] {label}: 同じカードでレポートと公式ニュースのスコアが違います（レポート側を残します）: "
                  f"{n['home']} レポート {theirs['home_score']}-{theirs['away_score']} / ニュース "
                  f"{n['home_score']}-{n['away_score']}", file=sys.stderr)
        else:
            nm = make_match(label, n["home"], n["away"], n["home_score"], n["away_score"], n["date"])
            nm["_news"] = True
            out.append(nm)
            added += 1
            print(f"[info] {label}: 公式ニュースにだけある試合を追加: {n['date']} "
                  f"{n['home']} {n['home_score']}-{n['away_score']} {n['away']}", file=sys.stderr)
    only_report = [m for m in out if not m.get("_news")]
    if news and only_report:
        for m in only_report:
            print(f"[warn] {label}: 公式ニュースに無いレポートの試合を残しました: "
                  f"{m['date']} {m['home']} {m['home_score']}-{m['away_score']} {m['away']}", file=sys.stderr)
    print(f"  {label}: ニュースから日付補完{filled}件・追加{added}件・スコア食い違い{conflicts}件")
    return out


def finalize_matches(matches: list[dict]) -> list[dict]:
    """内部用の項目を外し、日付順（日付なしは最後）に並べて id の重複を除く。"""
    out, seen = [], set()
    for m in sorted(matches, key=lambda x: (x["date"] is None, x["date"] or "", x["home_slug"])):
        if m["id"] in seen:
            continue
        seen.add(m["id"])
        out.append({k: v for k, v in m.items() if not k.startswith("_")})
    return out


def missing_legs(matches: list[dict], teams: set[str], rounds: int = 2) -> list[dict]:
    """全チームが総当たり（rounds 回戦）で当たるはずの組のうち、試合が足りない組。"""
    count: dict[frozenset, int] = {}
    for m in matches:
        k = frozenset((m["home"], m["away"]))
        count[k] = count.get(k, 0) + 1
    out = []
    ordered = sorted(teams)
    for i, a in enumerate(ordered):
        for b in ordered[i + 1:]:
            n = count.get(frozenset((a, b)), 0)
            if n < rounds:
                out.append({"home": a, "away": b, "home_slug": slug_for(a), "away_slug": slug_for(b),
                            "played": n, "expected": rounds})
    return out


def match_redirects(old_matches: list[dict], new_matches: list[dict]) -> dict[str, str]:
    """前回の試合ページの id のうち今回無くなったものを、同じカード・同じスコアの新しい id に対応づける。"""
    new_ids = {m["id"] for m in new_matches}
    by_key = {}
    for m in new_matches:
        by_key.setdefault((m["home_slug"], m["away_slug"], m["home_score"], m["away_score"]), m["id"])
    out = {}
    for m in old_matches:
        if m["id"] in new_ids:
            continue
        target = by_key.get((m["home_slug"], m["away_slug"], m["home_score"], m["away_score"]))
        if target and target != m["id"]:
            out[m["id"]] = target
    return out


# ---------------------------------------------------------------- 取得の本体

def fetch_division(div: int, label: str) -> dict | None:
    try:
        urls = list_section_urls(div)
    except Exception as e:
        print(f"  {label}: 節一覧の取得失敗（{e}）")
        return None
    if not urls:
        print(f"  {label}: インデックスページに節へのリンクが見つからない")
        return None
    urls.sort(key=section_order_key)
    matches: list[dict] = []
    failed: list[str] = []
    for url in urls:
        try:
            html = fetch(url)
        except Exception as e:
            print(f"  {label}: {url} 取得失敗（{e}）")
            failed.append(url)
            continue
        ms = parse_section(html, label, url)
        for m in ms:
            m["_sec"] = url
        matches.extend(ms)
        sec_name = url.rstrip("/").rsplit("/", 1)[-1]
        print(f"  {label} {sec_name}: 試合{len(ms)}件")
    if failed:
        # 一部の節だけ取れた不完全なデータで matches.json を上書きすると、取れなかった節の
        # 試合ページが消えて404になる（2026-11-14 の事故）。None を返して既存データを残す。
        print(f"::warning::{label}: {len(failed)}/{len(urls)}節の取得に失敗したため"
              f"今回の取得結果は採用せず、リポジトリの既存データを使います", file=sys.stderr)
        return None
    return {"report_matches": matches, "label": label}


def build_division(div: int, label: str, report_matches: list[dict], news: list[dict],
                   articles: dict[str, dict]) -> dict:
    """レポートの試合とニュースの試合を整理して、試合・順位・チーム・注記をまとめる。"""
    matches = drop_repeated_rows(report_matches, label)
    matches = drop_unconfirmed_in_section(matches, news, label)
    matches = merge_undated_twins(matches, label)
    matches = reconcile_with_news(matches, news, label)
    matches = finalize_matches(matches)
    teams = build_teams(matches, slug_for)
    standings = compute_standings(matches, slug_for)
    official = official_final_order(articles, div)
    complete = bool(official)
    result = {"matches": matches, "standings": standings, "teams": teams, "label": label,
              "season_complete": complete, "missing_legs": []}
    if complete:
        result["missing_legs"] = missing_legs(matches, set(teams))
        ours = [e["team"] for e in standings["総合"]]
        if ours == official:
            print(f"  {label}: 順位は公式ニュースの最終順位と一致（{len(ours)}チーム）")
        else:
            diff = [f"{i}位 公式={o} 当サイト={w}" for i, (o, w) in enumerate(zip(official, ours), 1) if o != w]
            print(f"[warn] {label}: 順位が公式ニュースの最終順位と違います: " + " / ".join(diff), file=sys.stderr)
    return result


def write_division(code: str, d: dict, old_matches: list[dict]) -> None:
    out_dir = DATA_DIR / code
    out_dir.mkdir(parents=True, exist_ok=True)
    meta = {
        "code": code,
        "region": "関東",
        "gender": "男子",
        "group": "関東大学サッカーリーグ",
        "league": d["label"],
        "season_year": CURRENT_SEASON,
        "source": "関東大学サッカー連盟",
        "source_url": REPORT_INDEX,
        "source_updated_at": date.today().isoformat(),
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "season_complete": d["season_complete"],
        "missing_legs": d["missing_legs"],
    }
    # 前回あって今回無い試合ページの id は、同じカードの新しい試合ページへ転送する（記録は積み上げる）
    redirects_path = out_dir / "redirects.json"
    try:
        redirects = json.loads(redirects_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        redirects = {}
    redirects.update(match_redirects(old_matches, d["matches"]))
    new_ids = {m["id"] for m in d["matches"]}
    redirects = {k: v for k, v in redirects.items() if k not in new_ids and v in new_ids}
    for name, value in (("matches", d["matches"]), ("standings", d["standings"]),
                        ("teams", d["teams"]), ("meta", meta)):
        (out_dir / f"{name}.json").write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
    if redirects:
        redirects_path.write_text(json.dumps(redirects, ensure_ascii=False, indent=1, sort_keys=True),
                                  encoding="utf-8")
    elif redirects_path.exists():
        redirects_path.unlink()


def main() -> list[str]:
    failures: list[str] = []
    ok = 0
    fetched: dict[int, dict] = {}
    for div, (code, label) in DIVISIONS.items():
        print(f"-- {label} ({code}) --")
        d = fetch_division(div, label)
        if d is None or not d["report_matches"]:
            kept = (DATA_DIR / code / "matches.json").exists()
            print(f"::warning::{code}: 取得失敗のため"
                  f"{'既存データを維持' if kept else '既存データなし'}", file=sys.stderr)
            if kept:
                failures.append(f"{code}: 取得できないか0件")
            continue
        fetched[div] = d
    print("-- 公式ニュース（結果）--")
    articles = fetch_news_articles()
    teams_by_div = {div: {t for m in d["report_matches"] for t in (m["home"], m["away"])}
                    for div, d in fetched.items()}
    news_by_div = news_results_by_division(articles, teams_by_div)
    for div, d in fetched.items():
        code, label = DIVISIONS[div]
        built = build_division(div, label, d["report_matches"], news_by_div.get(div, []), articles)
        try:
            old = json.loads((DATA_DIR / code / "matches.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            old = []
        reason = shrink_reason(DATA_DIR / code, built["matches"])
        if reason:
            failures.append(f"{code}: {reason}")
            continue
        write_division(code, built, old)
        played = sum(1 for m in built["matches"] if m["status"] == "played")
        undated = sum(1 for m in built["matches"] if not m["date"])
        print(f"{code}: {label} 試合{len(built['matches'])}件(結果{played}・日付なし{undated}) チーム{len(built['teams'])}")
        ok += 1
    print(f"done: {ok}/{len(DIVISIONS)} divisions")
    return failures


if __name__ == "__main__":
    main()
