import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import compose  # noqa: E402


class 問いの曜日のテスト(unittest.TestCase):
    def setUp(self):
        # ほかのテストが地域を入れ替えることがあるので、この設定だけ入れておく
        self._前 = compose.地域.地域
        self.addCleanup(setattr, compose.地域, "地域", self._前)
        compose.地域.地域 = {**self._前, "使う": {**self._前.get("使う", {}), "問いの曜日配り": True}}
        # ほかのテストが地域を福井に入れ替えたままのことがあるので、県名もこのテストの中で決める
        self.addCleanup(setattr, compose.地域, "県名", compose.地域.県名)
        compose.地域.県名 = "石川"

    def test_設定が無ければ何も足さない(self):
        compose.地域.地域 = {**self._前, "使う": {}}
        self.assertEqual(compose.問いの題材の指示(date(2026, 11, 24)), [])

    # 2026-11-29 統括決定：月・木・土＝言葉×県外、火・金・日＝県外で驚かれた習慣、水＝暮らし（週1本）
    def test_月木土は言葉(self):
        for d in (date(2026, 11, 30), date(2026, 12, 3), date(2026, 12, 5)):
            文 = compose.問いの題材の指示(d)[0]
            self.assertIn("土地の言葉 × 県外", 文)

    def test_火金日は習慣(self):
        for d in (date(2026, 12, 1), date(2026, 12, 4), date(2026, 12, 6)):
            self.assertIn("驚かれた習慣", compose.問いの題材の指示(d)[0])

    def test_水は暮らし(self):
        self.assertIn("暮らし × 県外", compose.問いの題材の指示(date(2026, 12, 2))[0])

    def test_例の県名は石川(self):
        文 = "\n".join(compose.問いの題材の指示(date(2026, 11, 30)))
        self.assertIn("石川の言葉", 文)
        self.assertNotIn("福井", 文)


if __name__ == "__main__":
    unittest.main()
