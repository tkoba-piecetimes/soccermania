# -*- coding: utf-8 -*-
"""全日本大学サッカー選手権大会（インカレ）の組み合わせ・日程・結果を公式の公開JSONから取得し、
data/tournaments/incare-2026.json に保存する。

データ出典: 日本サッカー協会（JFA）の大会ページ https://www.jfa.jp/match/alljapan_university_2026/
（主催は JFA と全日本大学サッカー連盟。JUFAの「試合結果」ページはこのJFAのページを公式の結果として案内している）。
大会ページが読み込んでいる match/schedule.json（試合）と match/fight.json（グループの順位）を使う。
出場チームの照合には、JUFAの「出場チーム・組合せ決定のお知らせ」ページも1回読む。

女子（インカレ女子）は末尾の build_women / main_women で、同じ形式の公開JSONから data/tournaments/incare-women-2026.json に保存する。

失敗したとき（接続できない・形式が変わった・結果が前回より減った）は、既存のJSONを書き換えずに終了し、
呼び出し元（fetch_all.py）に失敗の理由を返す。
ページには最後に取得できた内容と、その確認日時（as_of）が表示される。
"""
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from common import fetch

JST = timezone(timedelta(hours=9))
BASE = "https://www.jfa.jp/match/alljapan_university_2026"
JUFA_ENTRANTS_URL = "https://www.jufa.jp/news/news.php?kn=1931"
JUFA_LIST_URL = "https://www.jufa.jp/news/news_incolle.php"
OUT = Path(__file__).resolve().parent.parent / "data" / "tournaments" / "incare-2026.json"

# 開催要項（抜粋）第13条による各ラウンドの方式。
ROUNDS = [
    {"id": "round1", "name": "予選ラウンド", "path": "round1", "groups": [],
     "note": "20チームによる1試合制のノックアウト方式。勝者は決勝ラウンド、敗者は強化ラウンドに進む。"
             "90分で決着がつかない場合は延長30分、さらにPK戦。"},
    {"id": "round2", "name": "強化ラウンド", "path": "round2",
     "groups": [("group1", "グループ1"), ("group2", "グループ2"), ("group3", "グループ3")],
     "knockout": "final",
     "note": "予選で敗れた10チームと東北・四国の各第2代表の計12チームが、4チーム3組の総当たり戦。"
             "各組1位と、2位のうち最上位の1チームが準決勝・決勝を戦う。"},
    {"id": "round3", "name": "決勝ラウンド", "path": "round3",
     "groups": [("groupA", "Aグループ"), ("groupB", "Bグループ"), ("groupC", "Cグループ"), ("groupD", "Dグループ")],
     "knockout": "final",
     "note": "シード6チームと予選の勝者10チームの計16チームが4チームずつ4組に分かれて総当たり戦（90分のみ）。"
             "各組上位2チームがノックアウト方式の準々決勝・準決勝・決勝に進み、優勝を決める。"},
]
SOURCES = [
    {"label": "日本サッカー協会 第75回全日本大学サッカー選手権大会 日程・結果",
     "url": f"{BASE}/schedule_result/"},
    {"label": "全日本大学サッカー連盟 2026年度第75回大会 出場チーム・組合せ決定のお知らせ",
     "url": JUFA_ENTRANTS_URL},
    {"label": "全日本大学サッカー連盟 インカレ 大会情報", "url": JUFA_LIST_URL},
]


def _int(v):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def _norm_digits(s):
    return (s or "").translate(str.maketrans("０１２３４５６７８９", "0123456789")).strip()


def _get_json(rel):
    return json.loads(fetch(f"{BASE}/{rel}"))


def parse_match(m, known_teams, stage_override=None, group=None):
    """JFAの schedule.json の1試合を、競技に依存しない形に直す。"""
    date_raw, time_raw = m.get("matchDate", ""), m.get("matchTime", "")
    d = re.sub(r"/", "-", date_raw) if re.match(r"\d{4}/\d{2}/\d{2}$", date_raw) else None
    t = time_raw if re.match(r"\d{1,2}:\d{2}$", time_raw or "") else None
    sc = m.get("score") or {}
    hs, as_ = _int(sc.get("homeScore")), _int(sc.get("awayScore"))
    pk = None
    if _int(sc.get("homePKScore")) is not None and _int(sc.get("awayPKScore")) is not None:
        pk = [_int(sc["homePKScore"]), _int(sc["awayPKScore"])]
    out = {
        "no": _int(m.get("matchNumber")),
        "stage": stage_override or m.get("matchTypeName") or None,
        "group": group,
        "date": d, "time": t,
        "venue": (m.get("venueFullName") or m.get("venue") or "").strip() or None,
        "home_score": hs if hs is not None and as_ is not None else None,
        "away_score": as_ if hs is not None and as_ is not None else None,
        "extra_time": bool(sc.get("exMatch")) if hs is not None else False,
        "pk": pk,
    }
    for side in ("home", "away"):
        name = (m.get(f"{side}TeamName") or "").strip()
        label = (m.get(f"{side}TeamQualificationDescription") or "").strip()
        if name in known_teams:
            out[side], out[f"{side}_label"] = name, _norm_digits(label) or None
        else:  # 「Aグループ1位」「No.45の勝者」など、チームが未確定の枠
            out[side], out[f"{side}_label"] = None, name or None
    return out


def _team_names(sch_list):
    names = set()
    for sch in sch_list:
        for m in sch["matchScheduleList"]["matchSchedule"]:
            for side in ("home", "away"):
                if (m.get(f"{side}TeamQualificationDescription") or "").strip():
                    names.add(m[f"{side}TeamName"].strip())
    return names


def parse_standings(fight, qual_to_team):
    """fight.json の competitionStanding を、正式校名の順位表にする（順位・勝点は公式の値）。"""
    rows = []
    for t in fight["competitionStanding"]["team"]:
        m = re.search(r"\(([^)]*)\)\s*$", t["teamAbbreviatedName"])
        team = qual_to_team.get(_norm_digits(m.group(1))) if m else None
        if not team:
            raise ValueError(f"順位表の校名を特定できません: {t['teamAbbreviatedName']}")
        rows.append({
            "rank": _int(t["rank"]), "team": team, "points": _int(t["winPoint"]),
            "played": _int(t["games"]), "won": _int(t["win"]), "drawn": _int(t["tie"]),
            "lost": _int(t["lost"]), "gf": _int(t["getScorePoint"]), "ga": _int(t["lostScorePoint"]),
            "gd": _int(str(t["getLostSum"]).replace("+", "")),
        })
    return rows


def build(now):
    raw = {}  # round id -> {"matches": json, "groups": [(id, name, sch, fight)], "ko": json|None}
    for r in ROUNDS:
        entry = {"groups": [], "ko": None}
        if r["groups"]:
            for gid, gname in r["groups"]:
                entry["groups"].append((gid, gname,
                                        _get_json(f'{r["path"]}/{gid}/match/schedule.json'),
                                        _get_json(f'{r["path"]}/{gid}/match/fight.json')))
            entry["ko"] = _get_json(f'{r["path"]}/{r["knockout"]}/match/schedule.json')
        else:
            entry["ko"] = _get_json(f'{r["path"]}/match/schedule.json')
        raw[r["id"]] = entry

    all_sch = [e["ko"] for e in raw.values()] + [g[2] for e in raw.values() for g in e["groups"]]
    known = _team_names(all_sch)

    # 出場校（資格・地域）と、最初に出る試合のラウンド
    entrants, first_round = {}, {}
    for r in ROUNDS:
        e = raw[r["id"]]
        for sch in [e["ko"]] + [g[2] for g in e["groups"]]:
            for m in sch["matchScheduleList"]["matchSchedule"]:
                for side in ("home", "away"):
                    name = m[f"{side}TeamName"].strip()
                    q = _norm_digits(m.get(f"{side}TeamQualificationDescription"))
                    if name in known and q:
                        entrants.setdefault(name, q)
                        first_round.setdefault(name, r["name"])
    qual_to_team = {q: t for t, q in entrants.items()}

    rounds_out = []
    for r in ROUNDS:
        e = raw[r["id"]]
        item = {"id": r["id"], "name": r["name"], "note": r["note"], "groups": [], "knockout": []}
        for gid, gname, sch, fight in e["groups"]:
            ms = [parse_match(m, known, group=gname) for m in sch["matchScheduleList"]["matchSchedule"]]
            item["groups"].append({"id": gid, "name": gname, "matches": ms,
                                   "standings": parse_standings(fight, qual_to_team)})
        ko = e["ko"]["matchScheduleList"]["matchSchedule"]
        item["knockout"] = [parse_match(m, known) for m in ko]
        if not r["groups"]:  # 1試合制のラウンドは節名（第1節）を持たない
            for m in item["knockout"]:
                m["stage"] = None
        rounds_out.append(item)

    ent_out = []
    for team, q in entrants.items():
        region = q.split("地区")[0] if "地区" in q else q
        slot = q.split("地区")[1] if "地区" in q else ""
        ent_out.append({"team": team, "region": region, "slot": slot or "代表",
                        "qualification": q, "start_round": first_round[team]})
    order = ["北海道", "東北", "関東", "北信越", "東海", "関西", "中国", "四国", "九州"]
    ent_out.sort(key=lambda x: (order.index(x["region"]) if x["region"] in order else 99,
                                _int(re.sub(r"\D", "", x["slot"])) or 0))

    warnings = check_against_jufa(entrants)
    return {
        "id": "incare-2026",
        "name": "全日本大学サッカー選手権大会",
        "nickname": "インカレ",
        "full_name": "ASTRO SPORTS presents 2026年度 第75回 全日本大学サッカー選手権大会",
        "edition": "第75回", "year": 2026, "sport": "Soccer",
        "organizer": "日本サッカー協会・全日本大学サッカー連盟",
        "as_of": now.isoformat(timespec="seconds"),
        "sources": SOURCES,
        "display_order": ["round3", "round2", "round1"],   # 決勝ラウンド → 強化ラウンド → 予選ラウンド
        "rounds": rounds_out,
        "entrants": ent_out,
        "byes": [{"team": e["team"], "skips": "予選ラウンド", "starts": e["start_round"]}
                 for e in ent_out if e["start_round"] != "予選ラウンド"],
        "warnings": warnings,
    }


def check_against_jufa(entrants):
    """JUFAの参加チーム一覧（第N代表：校名）と照合する。食い違いは warnings に残す（取得は止めない）。"""
    try:
        html = fetch(JUFA_ENTRANTS_URL)
    except Exception as e:  # 照合は補助。失敗しても大会データの更新は続ける
        return [f"JUFAの参加チーム一覧を読めませんでした（照合なし）: {e}"]
    text = re.sub(r"<[^>]+>", "\n", html)
    jufa = set(re.findall(r"(?:第\d+)?代表：([^\s(（]+?)[(（]", text))
    ours = set(entrants)
    warns = []
    if jufa != ours:
        warns.append(f"JUFAの参加チーム一覧との差: JUFAのみ={sorted(jufa - ours)} / JFAのみ={sorted(ours - jufa)}")
    return warns


def finished(path):
    """決勝まで終わった大会は再取得しない。"""
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        last = d["rounds"][-1]["knockout"][-1]
        return last.get("home_score") is not None
    except Exception:
        return False


def check_not_regressed(path, data):
    """前回より、対戦が決まった試合か結果のある試合が減っていれば ValueError（項目名が変わっても例外にならないため）。"""
    if not path.exists():
        return
    old = json.loads(path.read_text(encoding="utf-8"))
    for label, key in (("対戦が決まった試合", "home"), ("結果のある試合", "home_score")):
        before, after = (sum(1 for r in d.get("rounds", [])
                             for ms in [r["knockout"]] + [g["matches"] for g in r["groups"]]
                             for m in ms if m.get(key) not in (None, ""))
                         for d in (old, data))
        if after < before:
            raise ValueError(f"{label}が{before}件から{after}件に減りました")


def main(now=None):
    if finished(OUT):
        print("[incare] 決勝まで終了済みのため取得を省略")
        return
    now = now or datetime.now(JST)
    try:
        data = build(now)
        check_not_regressed(OUT, data)
    except Exception as e:  # 取得・解析の失敗時は既存のJSONを残す
        return f"インカレ: {e}"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    n = sum(len(g["matches"]) for r in data["rounds"] for g in r["groups"]) + \
        sum(len(r["knockout"]) for r in data["rounds"])
    print(f"[incare] {n}試合・出場{len(data['entrants'])}校を保存（確認 {data['as_of']}）")
    for w in data["warnings"]:
        print(f"[warn] {w}", file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())


# ---------------------------------------------------------------- 全日本大学女子サッカー選手権大会（インカレ女子）
# 公式の公開JSON（match/schedule.json の1本）から、1回戦〜決勝の全試合と出場校を読む。
# 出場校の地域・枠は、各校の出場資格の説明（例「九州第１代表／福岡」）から取る。

WOMEN_BASE = "https://www.jfa.jp/match/university_womens_2026"
WOMEN_OUT = Path(__file__).resolve().parent.parent / "data" / "tournaments" / "incare-women-2026.json"
WOMEN_SOURCES = [
    {"label": "日本サッカー協会 第35回全日本大学女子サッカー選手権大会 日程・結果",
     "url": f"{WOMEN_BASE}/schedule_result/"},
    {"label": "日本サッカー協会 第35回全日本大学女子サッカー選手権大会 大会情報（大会要項）",
     "url": f"{WOMEN_BASE}/about.html"},
]
# 公式の試合区分（全角数字を半角にしたもの）→ (ラウンドid, 表示名)
WOMEN_ROUNDS = {"1回戦": ("r1", "1回戦"), "2回戦": ("r2", "2回戦"), "準々決勝": ("qf", "準々決勝"),
                "準決勝": ("sf", "準決勝"), "決勝戦": ("final", "決勝"), "決勝": ("final", "決勝")}
WOMEN_REGION_ORDER = ["北海道", "東北", "関東", "北信越", "東海", "関西", "中国", "四国", "九州"]
QUALIFICATION_RE = re.compile(r"^(?P<region>.+?)(?P<slot>第\d+代表|代表)$")


def parse_qualification(text):
    """「九州第1代表／福岡」→ ("九州", "第1代表")。「北海道代表／北海道」→ ("北海道", "代表")。
    地域名に「地区」は付かない（男子と書き方が違う）。読めなければ全体を地域として返す。"""
    head = _norm_digits(text).split("／")[0].strip()
    m = QUALIFICATION_RE.match(head)
    return (m.group("region"), m.group("slot")) if m else (head, "代表")


def build_women(sch, now):
    """schedule.json（読み込み済みの dict）から大会データを組み立てる。形は男子と同じ。"""
    competition = sch["matchScheduleList"]
    raw = competition["matchSchedule"]
    if not raw:
        raise ValueError("試合が1件も読めません")
    known = _team_names([sch])
    rounds = {}
    for m in raw:
        key = _norm_digits(m.get("matchTypeName")).replace(" ", "")
        if key not in WOMEN_ROUNDS:
            raise ValueError(f"知らない試合区分です: {m.get('matchTypeName')!r}")
        rid, name = WOMEN_ROUNDS[key]
        match = parse_match(m, known)
        match["stage"] = None   # 1試合制のラウンドは節名を持たない
        rounds.setdefault(rid, {"id": rid, "name": name, "note": "", "groups": [], "knockout": []})["knockout"].append(match)
    order = [rid for rid, _ in dict.fromkeys(WOMEN_ROUNDS.values())]
    rounds_out = [rounds[rid] for rid in order if rid in rounds]
    for r in rounds_out:
        r["knockout"].sort(key=lambda x: x["no"] or 0)

    # 出場校（地域・枠）と、最初に出るラウンド
    entrants, first_round = {}, {}
    for r in rounds_out:
        for m in r["knockout"]:
            for side in ("home", "away"):
                team, label = m.get(side), m.get(f"{side}_label")
                if team and label:
                    entrants.setdefault(team, label)
                    first_round.setdefault(team, r["name"])
    ent_out = []
    for team, label in entrants.items():
        region, slot = parse_qualification(label)
        ent_out.append({"team": team, "region": region, "slot": slot, "qualification": label,
                        "start_round": first_round[team]})
    ent_out.sort(key=lambda x: (WOMEN_REGION_ORDER.index(x["region"]) if x["region"] in WOMEN_REGION_ORDER else 99,
                                _int(re.sub(r"\D", "", x["slot"])) or 0))
    first_name = rounds_out[0]["name"]
    return {
        "id": "incare-women-2026",
        "name": "全日本大学女子サッカー選手権大会",
        "nickname": "インカレ女子",
        "full_name": competition.get("competitionName") or "第35回全日本大学女子サッカー選手権大会",
        "edition": "第35回", "year": 2026, "sport": "Soccer",
        "organizer": "公益財団法人日本サッカー協会・一般財団法人全日本大学女子サッカー連盟",
        "as_of": now.isoformat(timespec="seconds"),
        "sources": WOMEN_SOURCES,
        "rounds": rounds_out,
        "entrants": ent_out,
        "byes": [{"team": e["team"], "skips": first_name, "starts": e["start_round"]}
                 for e in ent_out if e["start_round"] != first_name],
        "warnings": [],
    }


def main_women(now=None):
    if finished(WOMEN_OUT):
        print("[incare-women] 決勝まで終了済みのため取得を省略")
        return
    now = now or datetime.now(JST)
    try:
        data = build_women(json.loads(fetch(f"{WOMEN_BASE}/match/schedule.json")), now)
        check_not_regressed(WOMEN_OUT, data)
    except Exception as e:  # 取得・解析の失敗時は既存のJSONを残す
        return f"インカレ女子: {e}"
    WOMEN_OUT.parent.mkdir(parents=True, exist_ok=True)
    WOMEN_OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    n = sum(len(r["knockout"]) for r in data["rounds"])
    print(f"[incare-women] {n}試合・出場{len(data['entrants'])}校を保存（確認 {data['as_of']}）")
