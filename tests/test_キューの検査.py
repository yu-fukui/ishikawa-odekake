import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("queue_check_test", ROOT / "scripts" / "キューの検査.py")
検査 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(検査)


def 投稿(id, at, text, thread=(), note=""):
    return {"id": id, "scheduled_at": at, "text": text, "thread": list(thread), "note": note}


class キューの検査(unittest.TestCase):
    """2026-12-26 統括：手書きの push で、作成と同じ決まりの引っかかりを AI なしで探す。"""

    def test_同じ店を14日のうちに出すと引っかかる(self):
        前 = 投稿("a", "2027-01-05T12:00:00+09:00", "福井市の「テスト食堂」。\n\nランチは11時からです。", ["https://example.com/a"])
        今 = 投稿("b", "2027-01-10T19:00:00+09:00", "福井市の「テスト食堂」。\n\n夜は18時からです。", ["https://example.com/b"])
        わけ = 検査.引っかかり(今, [前, 今], [前, 今])
        self.assertTrue(any("テスト食堂" in w for w in わけ), わけ)

    def test_同じ日に出典が重なると引っかかる(self):
        a = 投稿("a", "2027-01-10T12:00:00+09:00", "「Aまつり」。", ["出典元：https://example.com/x"])
        b = 投稿("b", "2027-01-10T19:00:00+09:00", "「Bの展示」。", ["出典元：https://example.com/x"])
        わけ = 検査.引っかかり(b, [a, b], [a, b])
        self.assertTrue(any("出典が重なって" in w for w in わけ), わけ)

    def test_PRの投稿にはあけ方を当てない(self):
        前 = 投稿("a", "2027-01-05T12:00:00+09:00", "1/20 に「テストまつり」。\n\nPR", ["https://example.com/a"])
        今 = 投稿("b", "2027-01-06T12:00:00+09:00", "1/20 に「テストまつり」。\n\nPR", ["https://example.com/a"])
        self.assertEqual(検査.引っかかり(今, [前, 今], [前, 今]), [])

    def test_自社の告知にはあけ方を当てない(self):
        前 = 投稿("a", "2027-01-05T12:30:00+09:00", "掲載を受け付けています。", note="「A」自社の告知")
        今 = 投稿("b", "2027-01-12T12:30:00+09:00", "掲載を受け付けています。", note="「A」自社の告知")
        self.assertEqual(検査.引っかかり(今, [前, 今], [前, 今]), [])


if __name__ == "__main__":
    unittest.main()
