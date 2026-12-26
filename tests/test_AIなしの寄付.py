import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("compose_for_ainashi_test", ROOT / "scripts" / "compose.py")
compose = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compose)
import ふるさと納税  # noqa: E402


class AIなしの寄付(unittest.TestCase):
    """2026-12-26 統括「compose に AI なしの道」：22時のふるさと納税を、フックと返礼品の一覧だけで組み立てる。"""

    def setUp(self):
        self.切り口 = {"名": "テスト", "問い": "テストの品", "探す語": ["テスト"], "フック": "テストは公式で確かめた一文です。"}
        品 = [{"名": f"テスト品{i}", "自治体": "テスト市", "url": f"https://example.com/{i}", "寄付額": 10000} for i in range(3)]
        self.kifu = {"name": "テストの品", "フック": self.切り口["フック"], "件数": 3,
                     "raw": {"切り口": self.切り口, "品": 品}}

    def test_本文はフックと一覧で最後にPR(self):
        e = compose.機械の寄付(self.kifu)
        self.assertTrue(e["text"].startswith("テストの品。\n\nテストは公式で確かめた一文です。"))
        self.assertIn("① ", e["text"])
        self.assertEqual(e["text"].splitlines()[-1], "PR")
        self.assertNotIn("http", e["text"])

    def test_返信は控除の注意つきで全部PRで終わる(self):
        e = compose.機械の寄付(self.kifu)
        self.assertTrue(any("ふるさと納税の控除について" in t for t in e["thread"]))
        self.assertTrue(all(t.splitlines()[-1] == "PR" for t in e["thread"]))

    def test_noteに切り口が機械で付く(self):
        self.assertTrue(compose.機械の寄付(self.kifu)["note"].startswith("切り口：テストの品"))


class 探す前に消す語(unittest.TestCase):
    def test_鯖江は鯖に当たらない(self):
        き = {"探す前に消す語": ["鯖江"], "探す語": ["鯖"]}
        self.assertFalse(ふるさと納税._語で当たる(き, {"名": "鯖江をもりあげるねこさん"}))
        self.assertTrue(ふるさと納税._語で当たる(き, {"名": "鯖缶 5種"}))


if __name__ == "__main__":
    unittest.main()
