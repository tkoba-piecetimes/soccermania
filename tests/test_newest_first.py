import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import generate_site as gs


class NewestFirst(unittest.TestCase):
    def test_order(self):
        ms = [{"id": 1, "date": "2026-10-03"}, {"id": 2, "date": "2026-10-10"}, {"id": 3, "date": "2026-10-03"},
              {"id": 4, "date": None}, {"id": 5, "date": "2026-09-01"}]
        self.assertEqual([m["id"] for m in gs.newest_first(ms)], [2, 1, 3, 5, 4])   # 同日は元の並び・日付なしは末尾

    def test_recent_results_newest_first(self):
        ms = [{"status": "played", "date": d, "home": "A", "away": "B"} for d in ("2026-10-10", "2026-09-01", "2026-10-03")]
        self.assertEqual([m["date"] for m in gs.recent_results("A", ms, 2)], ["2026-10-10", "2026-10-03"])


if __name__ == "__main__":
    unittest.main()
