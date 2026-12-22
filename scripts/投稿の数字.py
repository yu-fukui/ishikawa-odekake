"""出た投稿ごとの数字（閲覧・いいね・返信・再投稿・引用）を Threads API で取り、insights/投稿の数字.jsonl に残す。

2026-12-20 統括：福井の21時の問いへの返信が4日続けて0件だったため、福井に足した仕組み。2026-12-22 統括：
運用部・石川が週の振り返りで投稿ごとの views を使えるよう、石川にも同じ形で入れる（エキマエの scripts/投稿の数字.py と同じ形）。
- state/posted.json（出た投稿の post_id）と posts/queue.jsonl（本文・予定時刻・メモ）を突き合わせる
- 直近 35 日に出た投稿だけ。1 行 1 投稿。毎回まるごと書き直す（最新の数字だけ残す）
- 非公開の置き場（odekake-data の ishikawa/）に置く。公開のリポジトリ・ログには数字を出さない
使い方: THREADS_ACCESS_TOKEN=xxx python scripts/投稿の数字.py
"""
from __future__ import annotations

import json
import os
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

API = "https://graph.threads.net/v1.0"
JST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
POSTED = ROOT / "state/posted.json"
QUEUE = ROOT / "posts/queue.jsonl"
OUT = ROOT / "insights/投稿の数字.jsonl"
METRICS = ["views", "likes", "replies", "reposts", "quotes"]
見る日数 = int(os.environ.get("POST_INSIGHTS_DAYS", "35"))


def get(path: str, **params) -> dict:
    params["access_token"] = os.environ["THREADS_ACCESS_TOKEN"]
    url = f"{API}/{path}?{urllib.parse.urlencode(params)}"
    try:
        with urllib.request.urlopen(url, timeout=30) as res:
            return json.load(res)
    except urllib.error.HTTPError as e:
        return {"error": e.read().decode()[:300]}
    except (urllib.error.URLError, TimeoutError) as e:
        return {"error": str(e)[:300]}


def _行たち(text: str) -> dict[str, dict]:
    items = {}
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("id"):
            items[d["id"]] = d
    return items


def queue_items() -> dict[str, dict]:
    """今の queue に加えて、queue から消えた行も git の履歴から戻す（出たあとに消すことがあるため）。"""
    items: dict[str, dict] = {}
    try:
        hashes = subprocess.run(["git", "log", "--format=%h", "-60", "--", "posts/queue.jsonl"], cwd=ROOT,
                                capture_output=True, text=True, timeout=60).stdout.split()
    except (OSError, subprocess.SubprocessError):
        hashes = []
    for h in reversed(hashes):
        out = subprocess.run(["git", "show", f"{h}:posts/queue.jsonl"], cwd=ROOT, capture_output=True, text=True).stdout
        items.update(_行たち(out))
    if QUEUE.exists():
        items.update(_行たち(QUEUE.read_text(encoding="utf-8")))
    return items


def main() -> None:
    posted = json.loads(POSTED.read_text(encoding="utf-8")).get("posted", {})
    queue = queue_items()
    now = datetime.now(JST)
    始め = (now - timedelta(days=見る日数)).astimezone(timezone.utc).isoformat()
    rows = []
    for qid, p in posted.items():
        pid = p.get("post_id") if isinstance(p, dict) else None
        if not pid or str(p.get("posted_at") or "") < 始め:
            continue
        d = get(f"{pid}/insights", metric=",".join(METRICS))
        row = {"id": qid, "post_id": pid, "posted_at": p.get("posted_at"), "permalink": p.get("permalink"),
               "measured_at": now.isoformat(timespec="seconds")}
        if "error" in d:
            row["error"] = d["error"]
        else:
            for m in d.get("data", []):
                vals = m.get("values") or []
                row[m.get("name")] = (vals[0].get("value") if vals else (m.get("total_value") or {}).get("value"))
        q = queue.get(qid, {})
        row["scheduled_at"] = q.get("scheduled_at")
        row["問い"] = "問い" in str(q.get("note") or "") and "問いをやめ" not in str(q.get("note") or "")
        row["note"] = q.get("note", "")
        row["text"] = q.get("text", "")
        rows.append(row)
    rows.sort(key=lambda r: r.get("posted_at") or "")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    ok = [r for r in rows if "error" not in r]
    # 数字そのものはログに出さない（本数だけ）
    print(f"{len(rows)} 本（取れた {len(ok)} 本）を {OUT.relative_to(ROOT)} に書きました")


if __name__ == "__main__":
    main()
