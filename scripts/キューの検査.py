"""キューの検査（AI なし）。手書きの投稿が push されたときに、作成と同じ決まりで引っかかりを探して警告する。

2026-12-26 統括：「手書きが push されたときに走る『キューの検査』（7日・14日・3日のあけ方、PR枠と重ねない、
新店まとめの前に単独で出さない、出典の重なり）を AI なしで足し、引っかかったら警告。」

見るもの（compose.py の関数をそのまま使う。作成で落とす決まりと同じ）
- 同じお店・施設は前後14日、催しは7日あける（名で止める理由）
- 新店まとめに並ぶ店を、その前に単独で出さない／まとめに入れた催しを7日のうちに単独で出さない（同じ）
- 同じ出典は3日あけ、14日で2回まで（出典で止める理由）
- 同じ日の別の投稿と出典が重ならない
- 掲載中の PR 枠（有料案件）の催しを、ふつうの投稿で重ねない（PR枠の止める語）
- 閉店した店・グルメサイトの出典

PR の投稿（本文の最後が「PR」だけの行：有料案件・楽天）は、ふつうの投稿の決まりを当てない（CLAUDE.md の有料案件の決まり）。

使い方
  python3 scripts/キューの検査.py                 # 1つ前のコミットから増えた・変わった投稿だけ
  python3 scripts/キューの検査.py --base <rev>    # <rev> から増えた・変わった投稿だけ
  python3 scripts/キューの検査.py --all           # 今日から先の投稿を全部
  --json <path> で結果を JSON に書く（health-snapshot が読む）

引っかかっても終わりのコードは 0（警告だけ。失敗の通知は出さない）。--strict で 1 にする。
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compose  # noqa: E402


def _前の版(base: str) -> dict[str, dict]:
    try:
        r = subprocess.run(["git", "show", f"{base}:{compose.QUEUE_PATH}"], capture_output=True, text=True, timeout=60)
    except Exception:
        return {}
    if r.returncode != 0:
        return {}
    return {str(e["id"]): e for e in compose.parse_entries(r.stdout.splitlines()) if e.get("id")}


def _中身(e: dict) -> str:
    return json.dumps({k: e.get(k) for k in ("text", "thread", "scheduled_at")}, ensure_ascii=False, sort_keys=True)


def 見る投稿(entries: list[dict], base: str | None, 全部: bool, 今日: str) -> list[dict]:
    先 = [e for e in entries if str(e.get("scheduled_at", ""))[:10] >= 今日 and e.get("id")
         and not e.get("reply_to") and not e.get("reply_to_id")]
    if 全部:
        return 先
    前 = _前の版(base or "HEAD~1")
    return [e for e in 先 if str(e["id"]) not in 前 or _中身(前[str(e["id"])]) != _中身(e)]


def 引っかかり(e: dict, 全投稿: list[dict], entries: list[dict]) -> list[str]:
    at = str(e.get("scheduled_at", ""))
    d = datetime.strptime(at[:10], "%Y-%m-%d").date()
    text = str(e.get("text") or "")
    thread = [str(t) for t in (e.get("thread") or [])]
    urls = compose.source_urls(text, thread)
    出: list[str] = []
    if (閉 := compose.閉店の名("\n".join([text, *thread]))):
        出.append(f"閉店した店（{閉}）の話です")
    if (グ := compose.グルメサイトの出典(urls)):
        出.append(f"出典が {グ} です（食べログ・ホットペッパー・ヒトサラ・Retty は使わない）")
    if compose.PRの投稿(e):
        return 出   # 有料案件・楽天は、ふつうの投稿の決まりを当てない
    if "自社の告知" in str(e.get("note") or ""):
        return 出   # 掲載受付など、毎週くり返す自社の告知は、あけ方の決まりを当てない
    if (止 := compose.PR枠の止める語(text, thread, d)):
        出.append(f"掲載中の PR 枠の催し（{止}）が入っています。有料案件の催しは、ふつうの投稿で重ねて出しません")
    ほか = [x for x in 全投稿 if str(x.get("id")) != str(e.get("id"))]
    記 = compose.出典の記録(ほか, d)
    if (わけ := compose.出典で止める理由(urls, 記, d, compose.季節ものの投稿(e, d))):
        出.append(f"出典：{わけ}")
    名記 = compose.名の記録(ほか, d)
    名記.まとめ予定 = compose.次の新店まとめの名(d, ほか)
    if (わけ := compose.名で止める理由(e, 名記)):
        出.append(わけ)
    # 同じ日の別の投稿と出典が重ならないか（まとめページは別の出来事なので見ない）
    for x in entries:
        if str(x.get("id")) == str(e.get("id")) or str(x.get("scheduled_at", ""))[:10] != at[:10] or compose.PRの投稿(x):
            continue
        重 = {u for u in urls & compose.source_urls(str(x.get("text") or ""), [str(t) for t in (x.get("thread") or [])])
             if not compose.まとめページ.search(u)}
        if 重:
            出.append(f"同じ日の {str(x.get('scheduled_at'))[11:16]} と出典が重なっています（{sorted(重)[0]}）")
    return 出


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=os.environ.get("BASE_SHA", "").strip() or None)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--json")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args()
    if a.base and set(a.base) == {"0"}:
        a.base = None   # ブランチを新しく作った push（before が 0000…）は1つ前と比べる
    今日 = datetime.now(compose.JST).date().isoformat()
    entries = compose.parse_entries(compose.read_queue_lines())
    見る = 見る投稿(entries, a.base, a.all, 今日)
    結果 = []
    if 見る:
        with contextlib.redirect_stdout(io.StringIO()):
            全部 = {str(x["id"]): x for x in compose.過去の投稿(compose.新店の数える日数 + 2) if x.get("id")}
        for x in entries:
            if x.get("id"):
                全部[str(x["id"])] = x
        全投稿 = list(全部.values())
        for e in sorted(見る, key=lambda x: str(x.get("scheduled_at"))):
            for わけ in 引っかかり(e, 全投稿, entries):
                結果.append({"id": e["id"], "scheduled_at": e.get("scheduled_at"),
                             "先頭": str(e.get("text") or "").splitlines()[0][:30] if e.get("text") else "", "理由": わけ})
    for r in 結果:
        print(f"::warning::キューの検査：{str(r['scheduled_at'])[:16].replace('T', ' ')}（{r['id']}）{r['先頭']} … {r['理由']}")
    print(f"キューの検査：{len(見る)} 本を見て、引っかかりは {len(結果)} 件でした。")
    if (s := os.environ.get("GITHUB_STEP_SUMMARY")):
        with open(s, "a", encoding="utf-8") as f:
            f.write(f"### キューの検査\n{len(見る)} 本を見て、引っかかりは {len(結果)} 件\n\n")
            for r in 結果:
                f.write(f"- {str(r['scheduled_at'])[:16].replace('T', ' ')}（{r['id']}）{r['先頭']} … {r['理由']}\n")
    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(json.dumps({"日時": datetime.now(compose.JST).isoformat(timespec="minutes"),
                                            "見た本数": len(見る), "引っかかり": 結果}, ensure_ascii=False, indent=1) + "\n",
                                encoding="utf-8")
    return 1 if (a.strict and 結果) else 0


if __name__ == "__main__":
    sys.exit(main())
