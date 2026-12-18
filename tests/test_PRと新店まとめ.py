import json
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import compose  # noqa: E402


class PRの枠(unittest.TestCase):
    def test_PRの投稿は分がずれても同じ時の枠を埋める(self):
        entries = [
            {"id": "a", "text": "12月20日（日）はあした。\n\nPR", "scheduled_at": "2026-12-19T19:03:00+09:00"},
            {"id": "b", "text": "ふつうの紹介", "scheduled_at": "2026-12-19T12:30:00+09:00"},
        ]
        filled = compose.find_filled(entries, date(2026, 12, 19))
        self.assertIn(19, filled)
        self.assertNotIn(12, filled)


class 新店まとめ(unittest.TestCase):
    def _作る(self, items, 投稿, d):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "docs").mkdir()
            (Path(tmp) / "docs" / "data.json").write_text(json.dumps({"items": items}, ensure_ascii=False), encoding="utf-8")
            前 = os.getcwd()
            os.chdir(tmp)
            try:
                return compose.新店まとめ(d, 投稿)
            finally:
                os.chdir(前)

    def _店(self, 名, 日, 町="金沢市竪町", 足す=""):
        return {"kind": "スポット", "text": f"{町}に、カフェの「{名}」が{日[5:]}に{足す}オープン（いしかわスタイルの新店・リニューアル情報）",
                "area": 町[:3], "start": 日, "end": 日, "source": f"https://example.com/{名}"}

    def test_10日以内の店を新しい順に並べる(self):
        items = [self._店("A", "2026-12-10"), self._店("B", "2026-12-18"), self._店("C", "2026-12-01"),
                 self._店("D", "2026-12-17", 足す="プレ")]
        r = self._作る(items, [], date(2026, 12, 19))
        self.assertIsNotNone(r)
        self.assertIn("① B（金沢市竪町・12/18）", r["text"])
        self.assertIn("② A（金沢市竪町・12/10）", r["text"])
        self.assertNotIn("C", r["text"].replace("この", ""))
        self.assertNotIn("D（", r["text"])
        self.assertIn("https://example.com/B", r["thread"][0])

    def test_14日以内に出した店と2店未満は作らない(self):
        items = [self._店("A", "2026-12-10"), self._店("B", "2026-12-18")]
        投稿 = [{"text": "「A」を紹介", "scheduled_at": "2026-12-12T12:00:00+09:00"}]
        self.assertIsNone(self._作る(items, 投稿, date(2026, 12, 19)))


if __name__ == "__main__":
    unittest.main()
