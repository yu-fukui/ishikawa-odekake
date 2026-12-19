import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import compose  # noqa: E402


class まとめの名(unittest.TestCase):
    def test_まとめに入れた催しを7日のうちに単独で出さない(self):
        まとめ = {"id": "a", "text": "【石川】今週末の石川 3選\n\n① 🚌 金沢ライトアップバス（金沢市・12/19）\n"
                  "② 🎄 香林坊ツリー・ファンタジー（金沢市・〜2027/2/14）\n\n石川イベント",
                  "scheduled_at": "2026-12-18T19:00:00+09:00"}
        単独 = {"id": "b", "text": "金沢市香林坊で、「香林坊地区ツリーファンタジー」が灯ります。\n\n石川おでかけ",
                "scheduled_at": "2026-12-20T19:00:00+09:00"}
        記 = compose.名の記録([まとめ], date(2026, 12, 20))
        self.assertIn("香林坊ツリー・ファンタジー", 記.まとめの名)
        if compose.同じ名を見る:
            self.assertIsNotNone(compose.名で止める理由(単独, 記))
        記2 = compose.名の記録([まとめ], date(2026, 12, 26))
        self.assertIsNone(compose.名で止める理由(単独, 記2))

    def test_名の近さ(self):
        self.assertTrue(compose.まとめの名と同じ("香林坊地区ツリーファンタジー", "香林坊ツリー・ファンタジー"))
        self.assertFalse(compose.まとめの名と同じ("ひがし茶屋街", "にし茶屋街"))
        self.assertFalse(compose.まとめの名と同じ("金沢ライトアップバス", "金沢城公園・玉泉院丸庭園ライトアップ"))


if __name__ == "__main__":
    unittest.main()
