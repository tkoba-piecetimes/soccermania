# -*- coding: utf-8 -*-
"""関西・東北・北信越・関東の4地区と、全国大会（インカレ）を順番に取得する。

関東は football-system.jp（robots.txtで全クローラー拒否）には一切アクセスせず、
連盟公式サイト jufa-kanto.jp が自前HTMLで公開している節別マッチレポートページから取得する
（pipeline/fetch_kanto.py参照）。docs/soccer-sources.md参照。
"""
import sys
import traceback

import fetch_hokushinetsu
import fetch_incare
import fetch_kansai
import fetch_kanto
import fetch_tohoku
from common import report_failure


def main() -> int:
    steps = [
        ("関西（jufa-kansai.jp）", fetch_kansai.main),
        ("東北（jfa.jp 東北地区）", fetch_tohoku.main),
        ("北信越（hufl.info）", fetch_hokushinetsu.main),
        ("関東（jufa-kanto.jp 節別マッチレポート）", fetch_kanto.main),
        ("全国大会（インカレ・jfa.jp 大会ページ）", fetch_incare.main),
        ("全国大会（インカレ女子・jfa.jp 大会ページ）", fetch_incare.main_women),
    ]
    failures: list[str] = []
    for name, run in steps:
        print(f"=== {name} ===")
        try:
            result = run()   # 失敗の理由（文字列か文字列の一覧）。成功は None か空の一覧
        except Exception as exc:  # 1つの失敗でほかの取り込みを止めない
            traceback.print_exc()
            result = f"{name}: {exc}"
        failures += [result] if isinstance(result, str) else (result or [])
    if failures:
        report_failure("サッカーの取り込み失敗", "前回の内容を残します: " + " / ".join(failures))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
