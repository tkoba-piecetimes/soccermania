# -*- coding: utf-8 -*-
"""関西学生サッカー連盟（jufa-kansai.jp）から大学サッカーの日程・結果・順位を取得し、
data/leagues/<code>/ に正規化JSONとして保存する。

データ出典: 関西学生サッカー連盟 (https://www.jufa-kansai.jp/)
対象: 関西学生サッカーリーグ 1部・2部（3部以下は対象外。docs/soccer-sources.md参照）。
ページはShift_JISで配信されている。順位表は
`/meet/student/{year:02d}data/team_rank_{bu}.html` に公式集計が公開されているため
そちらを正とし、日程・結果表 `/meet/student/{year:02d}data/nittei_{bu}_{half}.html`
（前期=1・後期=2。後期開幕前は404になるため取得できたものだけ使う）と合わせて使う。
"""
import json
import re
import sys
import urllib.error
from datetime import date, datetime
from pathlib import Path

from common import fetch, match_date_iso, build_teams, shrink_reason
from team_slugs import slug_for

BASE = "https://www.jufa-kansai.jp"
CURRENT_SEASON = 2026
DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "leagues"

# (部) -> (リーグコード, 表示名)
DIVISIONS = {
    1: ("kansai-1-2026", "関西学生サッカーリーグ1部"),
    2: ("kansai-2-2026", "関西学生サッカーリーグ2部"),
}

RANK_ROW_RE = re.compile(
    r"<TR>\s*"
    r"<TD[^>]*><FONT[^>]*>(\d+)<BR></FONT></TD>\s*"      # 1 順位
    r"<TD[^>]*><FONT[^>]*>([^<]+)</FONT></TD>\s*"         # 2 チーム名
    r"<TD[^>]*><FONT[^>]*>(\d+)<BR></FONT></TD>\s*"      # 3 勝点
    r"<TD[^>]*><FONT[^>]*>(\d+)<BR></FONT></TD>\s*"      # 4 試合
    r"<TD[^>]*><FONT[^>]*>(\d+)<BR></FONT></TD>\s*"      # 5 勝数
    r"<TD[^>]*><FONT[^>]*>(\d+)<BR></FONT></TD>\s*"      # 6 分数
    r"<TD[^>]*><FONT[^>]*>(\d+)<BR></FONT></TD>\s*"      # 7 負数
    r"<TD[^>]*><FONT[^>]*>(\d+)<BR></FONT></TD>\s*"      # 8 総得点
    r"<TD[^>]*><FONT[^>]*>(\d+)<BR></FONT></TD>\s*"      # 9 総失点
    r"<TD[^>]*><FONT[^>]*>(-?\d+)<BR></FONT></TD>",       # 10 得失点差
    re.IGNORECASE | re.DOTALL)

MATCH_RE = re.compile(
    r"<td align=['\"]left['\"] valign=['\"]middle['\"] class=['\"]matrix_[a-z0-9]+['\"]>"
    r"<font class=['\"]fs_12['\"]>(\d{1,2})/(\d{1,2})[^<]*<br></font></td>\s*"
    r"<td align=['\"]center['\"] valign=['\"]middle['\"] class=['\"]matrix_[a-z0-9]+['\"]>\s*"
    r"<font class=['\"]fs_12['\"]>([^<]*)<br></font></td>\s*"
    r"<td align=['\"]center['\"] valign=['\"]middle['\"] class=['\"]matrix_[a-z0-9]+['\"]>"
    r"<font class=['\"]fs_12['\"]>([^<]+)<br></font></td>\s*"
    r"<td align=['\"]right['\"] valign=['\"]middle['\"] class=['\"]matrix_[a-z0-9]+['\"]>\s*"
    r"(.*?)</table></td>\s*"
    r"<td align=['\"]center['\"] valign=['\"]middle['\"] class=['\"]matrix_[a-z0-9]+['\"]>"
    r"<font class=['\"]fs_12['\"]>([^<]+)<br></font></td>\s*"
    r"<td align=['\"]center['\"] valign=['\"]middle['\"] class=['\"]matrix_[a-z0-9]+['\"]>"
    r"<font class=['\"]fs_12['\"]>([^<]+)<br></font></td>",
    re.IGNORECASE | re.DOTALL)


def strip_tags(s: str) -> str:
    return re.sub(r"<[^>]+>", "", s or "")


def rank_url(bu: int, year: int = CURRENT_SEASON) -> str:
    yy = year % 100
    return f"{BASE}/meet/student/{yy}data/team_rank_{bu}.html"


def nittei_url(bu: int, half: int, year: int = CURRENT_SEASON) -> str:
    yy = year % 100
    return f"{BASE}/meet/student/{yy}data/nittei_{bu}_{half}.html"


def parse_standings(html: str) -> list[dict]:
    entries = []
    for m in RANK_ROW_RE.finditer(html):
        rank, team, pts, games, wins, draws, losses, gf, ga, _diff_raw = m.groups()
        team = team.strip()
        gf_i, ga_i = int(gf), int(ga)
        diff = gf_i - ga_i  # 得失点差はスコア差から算出しなおす（表示の+符号を統一するため）
        entries.append({
            "rank": int(rank), "team": team, "slug": slug_for(team),
            "points": int(pts), "games": int(games), "wins": int(wins),
            "draws": int(draws), "losses": int(losses),
            "gf": gf_i, "ga": ga_i, "goals_for": gf_i,
            "goal_diff": f"+{diff}" if diff > 0 else str(diff),
        })
    return entries


def parse_matches(html: str, category_label: str, season_start_year: int) -> list[dict]:
    matches = []
    for mo, dd, time_raw, home, scoreblock, away, venue in MATCH_RE.findall(html):
        home, away, venue = home.strip(), away.strip(), venue.strip()
        if not home or not away:
            continue
        d_iso = match_date_iso(int(mo), int(dd), season_start_year)
        nums = re.findall(r"\d+", strip_tags(scoreblock))
        played = len(nums) >= 2
        hs, as_ = (int(nums[0]), int(nums[1])) if played else (None, None)
        t = time_raw.strip() or "未定"
        matches.append({
            "id": f"{d_iso or 'tbd'}-{slug_for(home)}-vs-{slug_for(away)}",
            "date": d_iso,
            "time": t,
            "category": category_label,
            "home": home,
            "away": away,
            "home_slug": slug_for(home),
            "away_slug": slug_for(away),
            "venue": venue or "未定",
            "status": "played" if played else "scheduled",
            "home_score": hs,
            "away_score": as_,
            "note": "",
        })
    return matches


def fetch_division(bu: int, label: str, year: int = CURRENT_SEASON) -> dict | None:
    matches: list[dict] = []
    failed: list[str] = []
    for half in (1, 2):
        name = "前期" if half == 1 else "後期"
        try:
            html = fetch(nittei_url(bu, half, year), encoding="shift_jis")
        except urllib.error.HTTPError as e:
            if half == 2 and e.code == 404:
                # 後期開幕前は日程ページが未公開で404になる（想定内。失敗扱いにしない）
                print(f"  {label} {name}: 未公開（404）")
                continue
            print(f"  {label} {name}: 取得失敗（{e}）")
            failed.append(name)
            continue
        except Exception as e:
            print(f"  {label} {name}: 取得失敗（{e}）")
            failed.append(name)
            continue
        ms = parse_matches(html, label, year)
        matches.extend(ms)
        print(f"  {label} {name}: 試合{len(ms)}件")
    try:
        rank_html = fetch(rank_url(bu, year), encoding="shift_jis")
        standings = parse_standings(rank_html)
    except urllib.error.HTTPError as e:
        standings = []
        if e.code == 404:
            # シーズン開幕前後は順位表が未公開で404になる（想定内。日程だけで続行）
            print(f"  {label} 順位表: 未公開（404）")
        else:
            print(f"  {label} 順位表: 取得失敗（{e}）")
            failed.append("順位表")
    except Exception as e:
        print(f"  {label} 順位表: 取得失敗（{e}）")
        failed.append("順位表")
        standings = []
    if failed:
        # 前期・後期・順位表のどれかが欠けた不完全なデータで上書きすると、取れなかった分の
        # 試合ページが消えて404になる（関東で起きた事故と同じ形）。None を返して既存データを残す。
        print(f"::warning::{label}: {'・'.join(failed)}の取得に失敗したため"
              f"今回の取得結果は採用せず、リポジトリの既存データを使います", file=sys.stderr)
        return None
    if not matches:
        return None
    return {
        "matches": matches,
        "standings": {"総合": standings},
        "teams": build_teams(matches, slug_for),
        "label": label,
    }


def main() -> list[str]:
    failures: list[str] = []
    ok = 0
    for bu, (code, label) in DIVISIONS.items():
        print(f"-- {label} ({code}) --")
        d = fetch_division(bu, label)
        if d is None:
            kept = (DATA_DIR / code / "matches.json").exists()
            print(f"::warning::{code}: 取得失敗のため"
                  f"{'既存データを維持' if kept else '既存データなし'}", file=sys.stderr)
            if kept:
                failures.append(f"{code}: 取得できないか0件")
            continue
        out_dir = DATA_DIR / code
        reason = shrink_reason(out_dir, d["matches"])
        if reason:
            failures.append(f"{code}: {reason}")
            continue
        out_dir.mkdir(parents=True, exist_ok=True)
        if not d["standings"].get("総合"):
            # 順位表が0件のときは、既存の順位表があれば空で上書きせず引き継ぐ
            try:
                old = json.loads((out_dir / "standings.json").read_text(encoding="utf-8"))
                if old.get("総合"):
                    d["standings"] = old
                    print(f"  {label} 順位表が0件のため既存の順位表を引き継ぎ")
            except (OSError, ValueError, AttributeError):
                pass
        played = sum(1 for m in d["matches"] if m["status"] == "played")
        meta = {
            "code": code,
            "region": "関西",
            "gender": "男子",
            "group": "関西学生サッカーリーグ",
            "league": label,
            "season_year": CURRENT_SEASON,
            "source": "関西学生サッカー連盟",
            "source_url": f"{BASE}/",
            "source_updated_at": date.today().isoformat(),
            "fetched_at": datetime.now().isoformat(timespec="seconds"),
        }
        (out_dir / "matches.json").write_text(
            json.dumps(d["matches"], ensure_ascii=False, indent=1), encoding="utf-8")
        (out_dir / "standings.json").write_text(
            json.dumps(d["standings"], ensure_ascii=False, indent=1), encoding="utf-8")
        (out_dir / "teams.json").write_text(
            json.dumps(d["teams"], ensure_ascii=False, indent=1), encoding="utf-8")
        (out_dir / "meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{code}: {label} 試合{len(d['matches'])}件(結果{played}) "
              f"チーム{len(d['teams'])} 順位表{len(d['standings'].get('総合', []))}件")
        ok += 1
    print(f"done: {ok}/{len(DIVISIONS)} divisions")
    return failures


if __name__ == "__main__":
    main()
