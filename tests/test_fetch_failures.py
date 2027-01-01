# -*- coding: utf-8 -*-
"""取り込みの失敗が成功扱いにならないことの確認（通信しない）。"""
import json
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import fetch_all
import fetch_incare as incare
import fetch_tohoku
from common import shrink_reason


def tournament(home, score):
    return {"rounds": [{"groups": [], "knockout": [{"home": home, "home_score": score}]}]}


def match(score):
    return {"home_score": score}


@mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "", "GITHUB_STEP_SUMMARY": ""})
class Failures(unittest.TestCase):
    def women(self, before, after):
        with TemporaryDirectory() as d:
            out = Path(d) / "w.json"
            text = json.dumps(before)
            out.write_text(text, encoding="utf-8")
            with mock.patch.object(incare, "WOMEN_OUT", out), \
                    mock.patch.object(incare, "finished", lambda p: False), \
                    mock.patch.object(incare, "fetch", lambda url: "{}"), \
                    mock.patch.object(incare, "build_women", lambda sch, now: after):
                self.assertTrue(incare.main_women())
            self.assertEqual(out.read_text(encoding="utf-8"), text)

    def test_lost_results_keep_previous_file(self):
        self.women(tournament("A大学", 1), tournament("A大学", None))

    def test_lost_teams_keep_previous_file(self):
        self.women(tournament("A大学", None), tournament(None, None))

    def test_shrunk_league_is_reported(self):
        with TemporaryDirectory() as d:
            out = Path(d)
            (out / "matches.json").write_text(json.dumps([match(1)] * 10), encoding="utf-8")
            self.assertIsNone(shrink_reason(out, [match(1)] * 9))
            self.assertIn("試合", shrink_reason(out, [match(1)] * 4))
            self.assertIn("結果", shrink_reason(out, [match(None)] * 10))

    def test_failed_league_keeps_previous_file_and_is_returned(self):
        with TemporaryDirectory() as d:
            code = fetch_tohoku.DIVISIONS[next(iter(fetch_tohoku.DIVISIONS))][0]
            (Path(d) / code).mkdir()
            (Path(d) / code / "matches.json").write_text("[]", encoding="utf-8")
            with mock.patch.object(fetch_tohoku, "DATA_DIR", Path(d)), \
                    mock.patch.object(fetch_tohoku, "fetch_division", lambda div, label: None):
                self.assertEqual(len(fetch_tohoku.main()), 1)
            self.assertEqual((Path(d) / code / "matches.json").read_text(encoding="utf-8"), "[]")

    def test_one_failure_exits_nonzero_after_all_steps(self):
        def down():
            raise OSError("down")
        with mock.patch.object(fetch_all.fetch_kansai, "main", down), \
                mock.patch.object(fetch_all.fetch_tohoku, "main", return_value=[]), \
                mock.patch.object(fetch_all.fetch_hokushinetsu, "main", return_value=[]), \
                mock.patch.object(fetch_all.fetch_kanto, "main", return_value=[]), \
                mock.patch.object(fetch_all.fetch_incare, "main", return_value=None), \
                mock.patch.object(fetch_all.fetch_incare, "main_women", return_value=None) as women:
            self.assertEqual(fetch_all.main(), 1)
        women.assert_called_once()


if __name__ == "__main__":
    unittest.main()
