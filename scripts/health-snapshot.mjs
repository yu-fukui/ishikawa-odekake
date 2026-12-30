// 状態をまとめる（2026-10-02 追加）
//
// 毎晩の定時確認（Cowork・WebFetch のみ）が「判定不能」になる項目を、
// Actions の中で先に調べて state/health.json に書いておく。
//
// - ワークフローの成否は Actions API で取る。Actions の中なら GITHUB_TOKEN が使えるので、
//   無認証で 403 になる問題（共有 IP のレート制限）を受けない。
// - 明日ぶんのキューは queue.jsonl から抜き出す。大きいファイルを丸ごと読ませないため。
//
// 取れなかったときこそ記録が要るので、失敗しても必ずファイルを書いてから終わる。
import fs from "node:fs";

const REPO = process.env.GITHUB_REPOSITORY;
const TOKEN = process.env.GITHUB_TOKEN || "";
const EXPECTED = Number(process.env.EXPECTED_PER_DAY || 0);
const QUEUE = process.env.QUEUE_PATH || "posts/queue.jsonl";
const OUT = process.env.OUT_PATH || "state/health.json";
const SKIP_API = process.env.SKIP_API === "true"; // 手元で試すとき用

const HOUR = 3600 * 1000;
const toJST = (iso) =>
  iso ? new Date(new Date(iso).getTime() + 9 * HOUR).toISOString().replace("T", " ").slice(0, 16) + " JST" : null;
const dateJST = (d) => new Date(d.getTime() + 9 * HOUR).toISOString().slice(0, 10);

const now = new Date();
const today = dateJST(now);
const tomorrow = dateJST(new Date(now.getTime() + 24 * HOUR));

async function gh(path) {
  const headers = { Accept: "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28" };
  if (TOKEN) headers.Authorization = `Bearer ${TOKEN}`;
  const res = await fetch(`https://api.github.com${path}`, { headers });
  if (!res.ok) throw new Error(`HTTP ${res.status} ${path}`);
  return res.json();
}

// 失敗した回の「なぜ」を、ジョブのアノテーションから最大3件拾う
async function failureReasons(runId) {
  const out = [];
  try {
    const { jobs } = await gh(`/repos/${REPO}/actions/runs/${runId}/jobs?per_page=20`);
    for (const job of jobs || []) {
      if (job.conclusion !== "failure") continue;
      const anns = await gh(`/repos/${REPO}/check-runs/${job.id}/annotations?per_page=20`);
      for (const a of anns) {
        if (a.annotation_level === "notice") continue;
        out.push(`${job.name}: ${String(a.message || "").replace(/\s+/g, " ").slice(0, 200)}`);
        if (out.length >= 3) return out;
      }
      const step = (job.steps || []).find((s) => s.conclusion === "failure");
      if (step && out.length === 0) out.push(`${job.name}: 「${step.name}」で失敗（アノテーションなし）`);
    }
  } catch (e) {
    out.push(`理由を取れませんでした（${e.message}）`);
  }
  return out;
}

async function workflows() {
  const { workflows: list } = await gh(`/repos/${REPO}/actions/workflows?per_page=100`);
  const result = [];
  for (const wf of list) {
    const file = wf.path.split("/").pop();
    const item = { 名前: wf.name, ファイル: file, 有効: wf.state === "active" };
    try {
      // job の if で飛ばした回（skipped。予約投稿のあとに起きて、時刻が違うので何もしなかった回）は数えない（2026-12-27）
      // 10分おきに飛ばした回が並ぶので、飛ばしていない回が見つかるまで5ページ（500回ぶん）まで読む（2026-12-28）
      let runs = [];
      for (let page = 1; page <= 5; page++) {
        const { workflow_runs: 全部 } = await gh(`/repos/${REPO}/actions/workflows/${wf.id}/runs?per_page=100&page=${page}`);
        runs = runs.concat(全部.filter((r) => r.conclusion !== "skipped"));
        if (runs.length >= 5 || 全部.length < 100) break;
      }
      const last = runs[0];
      if (!last) {
        result.push({ ...item, 判定: "一度も走っていない" });
        continue;
      }
      const done = runs.filter((r) => r.status === "completed");
      const lastOk = done.find((r) => r.conclusion === "success");
      const lastNg = done.find((r) => r.conclusion === "failure");
      const day = runs.filter((r) => now - new Date(r.created_at) < 24 * HOUR);
      item.最後の実行 = {
        時刻: toJST(last.created_at),
        結果: last.status === "completed" ? last.conclusion : last.status,
        きっかけ: last.event,
        URL: last.html_url,
      };
      item.最後の成功 = lastOk ? toJST(lastOk.created_at) : null;
      item.今日走ったか = dateJST(new Date(last.created_at)) === today;
      item["24時間の実行"] = day.length;
      item["24時間の失敗"] = day.filter((r) => r.conclusion === "failure").length;
      if (lastNg) {
        item.最後の失敗 = { 時刻: toJST(lastNg.created_at), URL: lastNg.html_url };
        // 理由は「最後の実行が失敗」のときだけ取りに行く（API 回数の節約）
        if (last.id === lastNg.id) item.最後の失敗.理由 = await failureReasons(lastNg.id);
      }
      item.判定 = last.status !== "completed" ? "実行中" : last.conclusion === "success" ? "成功" : "失敗";
    } catch (e) {
      item.判定 = "取得失敗";
      item.説明 = e.message;
    }
    result.push(item);
  }
  return result;
}

function tomorrowQueue() {
  if (!fs.existsSync(QUEUE)) return { 対象日: tomorrow, 説明: `${QUEUE} がありません` };
  const posts = [];
  const broken = [];
  fs.readFileSync(QUEUE, "utf8").split("\n").forEach((line, i) => {
    if (!line.trim()) return;
    try {
      const p = JSON.parse(line);
      if (String(p.scheduled_at || "").slice(0, 10) === tomorrow) posts.push(p);
    } catch {
      broken.push(i + 1);
    }
  });
  posts.sort((a, b) => String(a.scheduled_at).localeCompare(String(b.scheduled_at)));
  const hasLink = (s) => /https?:\/\//.test(s || "");
  const items = posts.map((p) => {
    const thread = Array.isArray(p.thread) ? p.thread.join("\n") : "";
    return {
      id: p.id,
      時刻: String(p.scheduled_at).slice(11, 16),
      "1行目": String(p.text || "").split("\n")[0].slice(0, 40),
      文字数: String(p.text || "").length,
      本文にリンク: hasLink(p.text),
      続きにリンク: hasLink(thread),
      出典元あり: /出典元/.test(p.text + thread),
      PRあり: /PR/.test(p.text + thread),
    };
  });
  const times = items.map((x) => x.時刻);
  // 機械で入れたもの（予備・宿まとめ・機械のまとめ・AI なしのふるさと納税）をのぞいた本数（2026-12-27 運用部・石川「手書きが4本未満なら警告」）
  const 機械 = /予備から|宿まとめ|機械で並べた|AI なしで機械|AI 無し/;
  const 手書き = posts.filter((p) => !機械.test(String(p.note || ""))).length;
  // 毎週土曜12時は運用部が手で入れるまとめの枠（作成は作らない。2026-10-24）。入れ忘れに気づけるように
  let 土曜まとめ = null;
  try {
    const 使う = JSON.parse(fs.readFileSync("region.json", "utf8")).使う || {};
    // 水曜12時も手入れ（今週オープンした店。2026-11-23 運用部・石川）。曜日は 使う.手入れの12時の曜日（0=月〜6=日）
    const 曜日 = 使う["手入れの12時の曜日"] || (使う["土曜12時は手入れのまとめ"] ? [5] : []);
    if (曜日.includes((new Date(`${tomorrow}T00:00:00Z`).getUTCDay() + 6) % 7)) {
      // 2026-12-18 から作成が新店まとめを並べる。並べられない日（新店が2つ未満）は空くので、運用部が手で入れる
      土曜まとめ = times.includes("12:00") ? "入っている" : "まだ入っていない（作成が新店まとめを並べられなかった。運用部が手で入れる枠）";
    }
  } catch {}
  return {
    対象日: tomorrow,
    本数: items.length,
    手書きの本数: 手書き,
    予定本数: EXPECTED || null,
    // 手入れの12時が空いているときは、予定の本数が足りていても「足りない」に1と出す（2026-12-22 運用部・石川：12/23 の空きを見落としかけた）
    足りない: EXPECTED ? Math.max(土曜まとめ?.startsWith("まだ") ? 1 : 0, EXPECTED - items.length) : null,
    時刻: times,
    ...(土曜まとめ ? { 土曜12時のまとめ: 土曜まとめ } : {}),
    同じ時刻が2本以上: [...new Set(times.filter((t, i) => times.indexOf(t) !== i))],
    読めない行: broken,
    投稿: items,
  };
}

const snapshot = {
  リポジトリ: REPO,
  作成時刻: toJST(now.toISOString()),
  今日: today,
  状態: "ok",
};

try {
  snapshot.明日のキュー = tomorrowQueue();
} catch (e) {
  snapshot.状態 = "一部失敗";
  snapshot.明日のキュー = { 対象日: tomorrow, 説明: e.message };
}

if (SKIP_API) {
  snapshot.ワークフロー = "SKIP_API=true のため取得していません";
} else {
  try {
    snapshot.ワークフロー = await workflows();
    // 毎日走るはずのもの（2026-10-08：情報集めの起動を cron-job.org だけにしたので、止まった日に気づけるように）
    const 毎日 = { "neta-collect.yml": "朝の情報集め", "threads-compose.yml": "翌日ぶんの作成" };
    const 警告 = [];
    // 翌日ぶんの作成を手動だけにしている県（福井。2026-12-08 代表「B」・12-25 代表「手書きを続ける」）と、
    // 「AI なし」の県（福井・石川。2026-12-26 統括。使う.作成はAIなし は true か、切りかえる日 "YYYY-MM-DD"）は、
    // 翌日のキューの手書き（機械で入れたものをのぞく）が 使う.手書きの最低本数 より少ないときに出す
    let 使う = {};
    try { 使う = JSON.parse(fs.readFileSync("region.json", "utf8")).使う || {}; } catch {}
    const 明日の日 = snapshot.明日のキュー?.対象日 || "";
    const AIなし = 使う["作成はAIなし"] === true || (typeof 使う["作成はAIなし"] === "string" && 明日の日 >= 使う["作成はAIなし"]);
    // 作成を手動だけにしていて「AI なし」でも走らせていない県だけ、作成の失敗・まだ走っていないを出さない
    if (使う["作成は手動だけ"] && !使う["作成はAIなし"]) delete 毎日["threads-compose.yml"];
    if (使う["作成は手動だけ"] || AIなし) {
      const 最低 = Number(使う["手書きの最低本数"] || 1);
      const 時 = Number(new Date().toLocaleString("en-US", { timeZone: "Asia/Tokyo", hour: "numeric", hour12: false }));
      const 本数 = snapshot.明日のキュー?.手書きの本数;
      if (時 >= 22 && typeof 本数 === "number" && 本数 < 最低) {
        警告.push(`明日（${明日の日}）の手書きの投稿が ${本数} 本です（${最低} 本より少ない）。手書きの投稿を入れてください`);  // 手書きは毎晩20時45分ごろに入るので、22時より前は見ない（2026-12-26 統括）
      }
    }
    for (const w of snapshot.ワークフロー) {
      if (毎日[w.ファイル] && w.今日走ったか === true && w.判定 === "失敗") 警告.push(`${毎日[w.ファイル]}（${w.ファイル}）が今日失敗しています。${w.最後の失敗?.理由 ? "理由：" + JSON.stringify(w.最後の失敗.理由).slice(0, 200) : "Actions のログを確かめてください"}`);
      // 情報集めの起動は月・木（cron-job.org）と水・金（予約投稿の 7:0x の回のあと。2026-12-27 代表「増やす」で週3回）。集めるのは月・水・金（2026-10-08 代表、10-28「週3にして」、11-07「週2回に」）。ほかの曜日は「まだ走っていない」を出さない（2026-10-24 運用部・石川）
      // 集める曜日は、neta-collect.yml の「集める日か」と同じ決め方にそろえる（2026-12-31 統括「集める曜日だけ見るように」）：
      // neta/設定.json の「軽くする」の期間中はその「情報集めの曜日」、それ以外は 月・木（neta-collect.yml の days="1 4"）（1=月 … 7=日）
      let 集める曜日 = [1, 4];
      try {
        const 軽く = JSON.parse(fs.readFileSync("neta/設定.json", "utf8"))["軽くする"] || {};
        if (軽く["情報集めの曜日"]?.length && today <= (軽く["まで"] || "")) 集める曜日 = 軽く["情報集めの曜日"];
      } catch {}
      const 集める日 = 集める曜日.map((d) => d % 7).includes(new Date(`${today}T00:00:00Z`).getUTCDay());
      if (w.ファイル === "neta-collect.yml" && !集める日) continue;
      // 集める日でも、起こすのは 7:00（cron-job.org・予約投稿の 7:0x の回のあと）。それより前の health では「まだ走っていない」を出さない
      if (w.ファイル === "neta-collect.yml" && Number(new Date().toLocaleString("en-US", { timeZone: "Asia/Tokyo", hour: "numeric", hour12: false })) < 8) continue;
      // 翌日ぶんの作成は20時。それより前（夜中・朝の health）は「まだ走っていない」が当たり前なので出さない（2026-12-27）
      const 今の時 = Number(new Date().toLocaleString("en-US", { timeZone: "Asia/Tokyo", hour: "numeric", hour12: false }));
      if (w.ファイル === "threads-compose.yml" && 今の時 < 21) continue;
      if (毎日[w.ファイル] && w.今日走ったか !== true) 警告.push(`${毎日[w.ファイル]}（${w.ファイル}）が今日まだ走っていません。cron-job.org の起動を確かめてください`);
      if (w.ファイル === "threads-post.yml" && (w["24時間の実行"] ?? 0) === 0) 警告.push("予約投稿（threads-post.yml）が24時間走っていません。cron-job.org の起動を確かめてください");
    }
    const 十二時 = snapshot.明日のキュー?.土曜12時のまとめ;
    // 翌日ぶんの作成（20時）が今日まだ走っていないうちは、空いていて当たり前なので出さない（2026-12-25 朝 3時に早すぎる警告が出た）
    const 作成済み = snapshot.ワークフロー.some((w) => w.ファイル === "threads-compose.yml" && w.今日走ったか === true);
    if (十二時?.startsWith("まだ") && 作成済み) 警告.push(`明日（${snapshot.明日のキュー.対象日}）12:00 の新店まとめ（手入れの枠）がまだ入っていません。作成が並べられなかった日です。運用部が手で入れてください`);
    // キューの検査（scripts/キューの検査.py。health-snapshot.yml で先に走らせる。2026-12-26 統括）
    try {
      const 検査 = JSON.parse(fs.readFileSync("state/キューの検査.json", "utf8"));
      for (const r of 検査.引っかかり || []) 警告.push(`キューの検査：${String(r.scheduled_at).slice(0, 16).replace("T", " ")}（${r.id}）${r.先頭} … ${r.理由}`);
    } catch {}
    if (警告.length) {
      snapshot.状態 = "要確認";
      snapshot.警告 = 警告;
      for (const m of 警告) console.log(`::warning::${m}`);
    }
  } catch (e) {
    snapshot.状態 = "一部失敗";
    snapshot.ワークフロー = { 説明: `一覧を取れませんでした（${e.message}）` };
  }
}

fs.mkdirSync(OUT.split("/").slice(0, -1).join("/") || ".", { recursive: true });
fs.writeFileSync(OUT, JSON.stringify(snapshot, null, 2) + "\n");
console.log(`${OUT} を書きました（状態: ${snapshot.状態}）`);
if (process.env.GITHUB_STEP_SUMMARY) {
  const q = snapshot.明日のキュー;
  fs.appendFileSync(
    process.env.GITHUB_STEP_SUMMARY,
    `## 状態のまとめ\n\n- 明日 ${q.対象日}: ${q.本数 ?? "?"} 本（予定 ${q.予定本数 ?? "未設定"}）\n- 状態: ${snapshot.状態}\n`
  );
}
