# -*- coding: utf-8 -*-
"""全国大会（インカレ・大学選手権・全日本選手権など）の組み合わせ・日程・結果ページの共通の描画。

競技に依存しない。7つの部活メディアで同じファイルを使えるように、サイト固有の値
（チームページへのリンク・帯・ページの外枠）は呼び出し側から渡す。

大会データ（data/tournaments/<大会>.json）の形:
  id, name, nickname, full_name, edition, year, sport（schema.orgのsport名）
  as_of      公式で内容を確かめた日時（ISO8601・必須。ページに表示する）
  sources    [{label, url}]（必須。ページに出典として表示する）
  display_order  ラウンドidの表示順（任意。読者の関心が高い順。無ければ開催順）
  rounds     [{id, name, note,
               groups:   [{id, name, matches:[試合], standings:[順位]}]   # グループ戦（総当たり）
               knockout: [試合]}]                                        # 勝ち抜き戦・1試合制
  entrants   [{team, region, slot, qualification, start_round}]
  byes       [{team, skips, starts}]   # 前のラウンドの免除（1回戦免除・シード）
  試合: {no, stage, group, date(YYYY-MM-DD|null), time(HH:MM|null), venue|null,
         home|null, home_label, away|null, away_label,
         home_score|null, away_score|null, extra_time, pk:[h,a]|null}
        home/away が null のときは未確定の枠（home_label に「Aグループ1位」など）。
  順位: {rank, team, points, played, won, drawn, lost, gf, ga, gd}
日程・会場が未定の試合は date / time / venue が null。スコアが無い試合は home_score が null。
"""
import json
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path

JST = timezone(timedelta(hours=9))
WEEKDAYS_JP = ["月", "火", "水", "木", "金", "土", "日"]
# 開始からこの時間を過ぎてもスコアが無い試合は「結果反映待ち」とする
RESULT_WAIT = timedelta(hours=3)
NEXT_LIMIT = 8


def load(path, overrides_path=None):
    """大会JSONを読む。無ければ None。overrides は公式の別資料で確かめた未確定枠の校名など。"""
    path = Path(path)
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    for key in ("as_of", "sources", "rounds"):
        if not data.get(key):
            raise ValueError(f"{path.name}: {key} が必要です（確認日時と出典は必須）")
    if overrides_path and Path(overrides_path).exists():
        apply_overrides(data, json.loads(Path(overrides_path).read_text(encoding="utf-8")))
    return data


def apply_overrides(data, overrides):
    """公式のJSONでまだ未確定の枠にだけ、別の公式資料で確かめた校名を入れる（確定した枠は上書きしない）。
    overrides: {"matches": {"<試合番号>": {"home": 校名, "away": 校名, "source": URL, "checked": 日付}}}"""
    for m in iter_matches(data):
        o = overrides.get("matches", {}).get(str(m["no"]))
        if not o:
            continue
        for side in ("home", "away"):
            if m.get(side) is None and o.get(side):
                m[side] = o[side]
                m["resolved_by"] = o.get("source")


def iter_matches(data):
    for r in data["rounds"]:
        for g in r.get("groups", []):
            yield from g["matches"]
        yield from r.get("knockout", [])


def _start(m):
    if not m.get("date"):
        return None
    hhmm = m.get("time") or "23:59"
    return datetime.fromisoformat(f'{m["date"]}T{hhmm}:00').replace(tzinfo=JST)


def status(m, now):
    """finished（結果あり）/ pending（結果反映待ち）/ upcoming（これから）/ tbd（日程未定）"""
    if m.get("home_score") is not None:
        return "finished"
    start = _start(m)
    if start is None:
        return "tbd"
    return "pending" if now > start + RESULT_WAIT else "upcoming"


def _sort_key(m):
    return (m.get("date") or "9999-99-99", m.get("time") or "99:99", m.get("no") or 0)


def date_jp(iso):
    if not iso:
        return "日程未定"
    d = datetime.fromisoformat(iso)
    return f"{d.month}月{d.day}日（{WEEKDAYS_JP[d.weekday()]}）"


def as_of_jp(iso):
    d = datetime.fromisoformat(iso)
    return f"{d.year}年{d.month}月{d.day}日 {d.hour}:{d.minute:02d}"


def score_text(m):
    """90分・延長・PK戦を含めた表示。延長でスコアが動いた試合は「延長」、PK戦は結果を添える。"""
    if m.get("home_score") is None:
        return ""
    s = f'{m["home_score"]} - {m["away_score"]}'
    if m.get("pk"):
        return f'{s}（PK {m["pk"][0]}-{m["pk"][1]}）'
    if m.get("extra_time"):
        return f"{s}（延長）"
    return s


def _team_cell(m, side, team_link):
    name = m.get(side)
    if name is None:
        label = m.get(f"{side}_label")
        return f'<span class="note">{escape(label)}</span>' if label else '<span class="note">未定</span>'
    href = team_link(name) if team_link else None
    return f'<a href="{escape(href)}">{escape(name)}</a>' if href else escape(name)


def _result_cell(m, now):
    st = status(m, now)
    if st == "finished":
        return f'<td class="score">{escape(score_text(m))}</td>'
    if st == "pending":
        return '<td class="score"><span class="note">結果反映待ち</span></td>'
    return '<td class="score">—</td>'


def iter_round_matches(data):
    """(ラウンド, 試合) の組。"""
    for r in data["rounds"]:
        for m in [m for g in r.get("groups", []) for m in g["matches"]] + list(r.get("knockout", [])):
            yield r, m


def stage_label(data, r, m, with_round=True):
    """試合の区分。ラウンドが複数ある大会では「決勝ラウンド Aグループ 第2節」のようにラウンド名を付ける。"""
    parts = [r["name"]] if with_round and len(data["rounds"]) > 1 else []
    parts += [x for x in (m.get("group"), m.get("stage")) if x]
    return " ".join(parts)


def display_rounds(data):
    """表示するラウンドの順。data["display_order"]（ラウンドidの並び）があればそれに従い、無ければ開催順。"""
    order = data.get("display_order")
    if not order:
        return list(data["rounds"])
    by_id = {r["id"]: r for r in data["rounds"]}
    return [by_id[i] for i in order if i in by_id] + [r for r in data["rounds"] if r["id"] not in order]


def match_rows(matches, now, team_link, label=None):
    """label: 試合 -> 区分の文字列（None なら区分の列を出さない）。"""
    rows = []
    for m in sorted(matches, key=_sort_key):
        t = escape(m.get("time") or "未定")
        rows.append(
            f'<tr><td class="when">{escape(date_jp(m.get("date")))}<br><span class="note">{t}</span></td>'
            + f'<td class="vs">{_team_cell(m, "home", team_link)} vs {_team_cell(m, "away", team_link)}</td>'
            + _result_cell(m, now)
            + (f'<td class="stage">{escape(label(m))}</td>' if label else "")
            + f'<td class="venue">{escape(m.get("venue") or "会場未定")}</td></tr>')
    return "".join(rows)


def match_table(matches, now, team_link, label=None):
    stage_th = "<th>区分</th>" if label else ""
    return ('<div class="tbl tour"><table><thead><tr><th>日付・時間</th>'
            f'<th>対戦</th><th>スコア</th>{stage_th}<th>会場</th></tr></thead>'
            f'<tbody>{match_rows(matches, now, team_link, label)}</tbody></table></div>')


def standings_table(rows, team_link):
    body = ""
    for e in rows:
        href = team_link(e["team"]) if team_link else None
        name = f'<a href="{escape(href)}">{escape(e["team"])}</a>' if href else escape(e["team"])
        gd = f'+{e["gd"]}' if e["gd"] > 0 else str(e["gd"])
        body += (f'<tr><td class="rank">{e["rank"]}</td><td>{name}</td><td><strong>{e["points"]}</strong></td>'
                 f'<td>{e["played"]}</td><td>{e["won"]}-{e["drawn"]}-{e["lost"]}</td>'
                 f'<td>{e["gf"]}-{e["ga"]}</td><td>{gd}</td></tr>')
    return ('<div class="tbl tour tour-st"><table><thead><tr><th>順位</th><th>チーム</th><th>勝点</th><th>試合</th>'
            '<th>勝-分-敗</th><th>得点-失点</th><th>得失</th></tr></thead>'
            f'<tbody>{body}</tbody></table></div>')


def _span_text(data):
    dates = sorted(m["date"] for m in iter_matches(data) if m.get("date"))
    return (dates[0], dates[-1]) if dates else (None, None)


def _final(data):
    """最後のラウンドの最後の勝ち抜き戦（決勝）。"""
    for r in reversed(data["rounds"]):
        if r.get("knockout"):
            return sorted(r["knockout"], key=_sort_key)[-1]
    return None


def overview_html(data):
    first, last = _span_text(data)
    final = _final(data)
    rows = [("大会名", data["full_name"])]
    if first:
        rows.append(("期間", f'{date_jp(first)}〜{date_jp(last)}'))
    if final and final.get("date"):
        t = f' {final["time"]}キックオフ' if final.get("time") else ""
        rows.append(("決勝", f'{date_jp(final["date"])}{t}・{final.get("venue") or "会場未定"}'))
    rows.append(("方式", "、".join(r["name"] for r in data["rounds"]) + f'（全{sum(1 for _ in iter_matches(data))}試合）'))
    ents = data.get("entrants", [])
    if ents:
        regions = {}
        for e in ents:
            regions[e["region"]] = regions.get(e["region"], 0) + 1
        rows.append(("出場校", f'{len(ents)}校（' + "・".join(f"{k}{v}" for k, v in regions.items()) + "）"))
    rows.append(("確認日時", f'{as_of_jp(data["as_of"])}（公式サイトで確認した時点）'))
    trs = "".join(f"<tr><th>{escape(k)}</th><td>{escape(v)}</td></tr>" for k, v in rows)
    return f'<section><h2>大会の概要</h2><div class="tbl"><table class="detail"><tbody>{trs}</tbody></table></div></section>'


def next_html(data, now, team_link):
    pairs = {id(m): (r, m) for r, m in iter_round_matches(data) if status(m, now) in ("upcoming", "tbd")}
    if not pairs:
        return ""
    picks = sorted((m for _, m in pairs.values()), key=_sort_key)[:NEXT_LIMIT]
    return ('<section><h2>次の試合</h2>'
            + match_table(picks, now, team_link, label=lambda m: stage_label(data, pairs[id(m)][0], m))
            + '<p class="note">組み合わせが決まっていない準決勝・決勝は、前のラウンドの結果が出た後に校名が入ります。</p></section>')


def results_html(data, now, team_link):
    out = '<section><h2>結果（ラウンド別）</h2>'
    byes = data.get("byes", [])
    for r in display_rounds(data):
        ms = [m for g in r.get("groups", []) for m in g["matches"]] + list(r.get("knockout", []))
        out += f'<h3>{escape(r["name"])}</h3>'
        if r.get("note"):
            out += f'<p class="note">{escape(r["note"])}</p>'
        skipped = [b for b in byes if b["starts"] == r["name"]]
        if skipped:
            by_skip = {}
            for b in skipped:
                by_skip.setdefault(b["skips"], []).append(b["team"])
            for skips, teams in by_skip.items():
                out += (f'<p class="note">{escape(skips)}を免除され、{escape(r["name"])}から出場: '
                        + escape("・".join(teams)) + "</p>")
        has_label = bool(r.get("groups") or any(m.get("stage") for m in ms))
        out += match_table(ms, now, team_link,
                           label=(lambda m, r=r: stage_label(data, r, m, with_round=False)) if has_label else None)
        out += standings_html(r, team_link)
    return out + "</section>"


def standings_html(r, team_link):
    """1つのラウンドのグループ順位。そのラウンドの試合表のすぐ下に置く。"""
    parts = [f'<h4>{escape(r["name"])} {escape(g["name"])} 順位</h4>' + standings_table(g["standings"], team_link)
             for g in r.get("groups", []) if g.get("standings")]
    if not parts:
        return ""
    return '<p class="note">順位・勝点は公式発表の値です（勝点は勝利3・引き分け1・敗戦0）。</p>' + "".join(parts)


def entrants_html(data, team_link):
    ents = data.get("entrants", [])
    if not ents:
        return ""
    rows = ""
    for e in ents:
        href = team_link(e["team"]) if team_link else None
        name = f'<a href="{escape(href)}">{escape(e["team"])}</a>' if href else escape(e["team"])
        skipped = next((b for b in data.get("byes", []) if b["team"] == e["team"]), None)
        start = f'{e["start_round"]}から' + (f'（{skipped["skips"]}免除）' if skipped and skipped["starts"] == e["start_round"] else "")
        rows += (f'<tr><td>{escape(e["region"])}</td><td>{escape(e["slot"])}</td><td>{name}</td>'
                 f'<td>{escape(start)}</td></tr>')
    return ('<section><h2>出場校</h2>'
            '<p class="note">地域の代表枠と、最初に出るラウンドです。当サイトにチームページがある学校はリンクしています。</p>'
            '<div class="tbl"><table><thead><tr><th>地域</th><th>枠</th><th>チーム</th><th>出場</th></tr></thead>'
            f'<tbody>{rows}</tbody></table></div></section>')


def sources_html(data):
    items = "".join(f'<li><a href="{escape(s["url"])}" rel="noopener">{escape(s["label"])}</a></li>'
                    for s in data["sources"])
    return ('<section><h2>出典</h2>'
            f'<p class="note">{escape(as_of_jp(data["as_of"]))}（日本時間）に上記の公式サイトの掲載内容を確認して作成しています。'
            '試合の結果・日程・会場は変更されることがあります。最新の確定情報は公式サイトをご確認ください。</p>'
            f'<ul>{items}</ul></section>')


def jsonld(data, site_url, canonical, team_label=lambda n: n):
    """大会全体の SportsEvent（試合を subEvent に持つ）。"""
    first, last = _span_text(data)
    final = _final(data)
    sub = []
    rm = {id(m): r for r, m in iter_round_matches(data)}
    for m in sorted(iter_matches(data), key=_sort_key):
        if not (m.get("date") and m.get("home") and m.get("away")):
            continue
        label = stage_label(data, rm[id(m)], m)
        ev = {"@type": "SportsEvent",
              "name": f'{data["nickname"]}{data["year"]} {label + " " if label else ""}{m["home"]} vs {m["away"]}',
              "startDate": f'{m["date"]}T{m["time"]}:00+09:00' if m.get("time") else m["date"],
              "homeTeam": {"@type": "SportsTeam", "name": team_label(m["home"])},
              "awayTeam": {"@type": "SportsTeam", "name": team_label(m["away"])},
              "sport": data["sport"]}
        if m.get("venue"):
            ev["location"] = {"@type": "Place", "name": m["venue"]}
        sub.append(ev)
    d = {"@context": "https://schema.org", "@type": "SportsEvent",
         "name": data["full_name"], "sport": data["sport"], "url": canonical,
         }
    if data.get("organizer"):
        d["organizer"] = {"@type": "Organization", "name": data["organizer"]}
    if first:
        d["startDate"], d["endDate"] = first, last
    if final and final.get("venue"):
        d["location"] = {"@type": "Place", "name": final["venue"]}
    if sub:
        d["subEvent"] = sub
    return '<script type="application/ld+json">' + json.dumps(d, ensure_ascii=False) + "</script>"


def render_sections(data, now, team_link=None):
    """概要 → 次の試合 → 結果（ラウンド別。グループ順位は各ラウンドの試合表の下）→ 出場校 の本文
    （出典は sources_html を最後に付ける）。"""
    return (overview_html(data) + next_html(data, now, team_link) + results_html(data, now, team_link)
            + entrants_html(data, team_link))
