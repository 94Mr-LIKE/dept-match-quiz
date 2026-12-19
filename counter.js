"use strict";
/*
 * 網頁版才有的來客計數器（後端 tools/counter/worker.js；本機測試版沒有這個檔，不計數、不發任何請求）。
 *
 * - 只送「+1」：POST /visit、POST /done 沒有內容、沒有查詢參數，不含作答，也不記你是誰。
 * - 只有在測驗的正式網站（SITE_ORIGIN）才啟用；本機預覽、file://、其他網域完全不發請求，計數那一行維持隱藏。
 * - 來訪：首頁載入時送一次；同一個瀏覽器分頁只送一次（sessionStorage 的 VISIT_FLAG）。
 * - 做完：結果頁第一次顯示某一次作答的結果時送一次（api.js 呼叫 reportDone）。「同一次作答」看匿名紀錄的
 *   record_id（作答一開始就隨機產生，重新整理、自選方向續答都不變；重新作答會換新的），DONE_FLAG 記上一次送過的 record_id。
 * - 先記旗標再送；記不住旗標就不送（免得每次都 +1）；連不上、逾時、伺服器錯誤都不重送。
 * - 讀數字：3 秒逾時；離線、404、格式不對 → 不顯示。不丟例外、程式不在主控台印任何東西、不影響作答。
 * 測試：node web_src/test_counter.mjs（opts 可注入假的 fetch、storage、origin）。
 */
(function () {
  const COUNTER_URL = "https://dm-counter.mr-bigboss-office.workers.dev";
  const SITE_ORIGIN = "https://94mr-like.github.io";
  const VISIT_FLAG = "dept-match:counted-visit", DONE_FLAG = "dept-match:counted-done";
  const TIMEOUT_MS = 3000, MAX_COUNT = 1e9;

  function fetchOf(opts) {
    if (opts.fetch) return opts.fetch;
    return typeof fetch === "function" ? fetch : null;
  }

  function storageOf(opts) {
    if ("storage" in opts) return opts.storage;
    try { return sessionStorage; } catch { return null; }
  }

  /** 只有在正式網站、而且瀏覽器有 fetch 時才啟用 */
  function enabled(opts = {}) {
    let origin = opts.origin;
    if (origin === undefined) {
      try { origin = location.origin; } catch { return false; }
    }
    return origin === SITE_ORIGIN && typeof fetchOf(opts) === "function";
  }

  /** 有逾時的請求：成功回傳 JSON，其他（逾時、離線、非 2xx、不是 JSON）一律回傳 null，不丟例外 */
  function request(path, method, opts) {
    const f = fetchOf(opts);
    if (!f) return Promise.resolve(null);
    const ctrl = typeof AbortController === "function" ? new AbortController() : null;
    const init = {method, mode: "cors", credentials: "omit", cache: "no-store", redirect: "error", referrerPolicy: "no-referrer"};
    if (method === "POST") init.keepalive = true;
    if (ctrl) init.signal = ctrl.signal;
    return new Promise(resolve => {
      let timer = null, finished = false;
      const finish = value => {
        if (finished) return;
        finished = true;
        clearTimeout(timer);
        resolve(value);
      };
      timer = setTimeout(() => {
        try { if (ctrl) ctrl.abort(); } catch { /* 忽略 */ }
        finish(null);
      }, opts.timeoutMs || TIMEOUT_MS);
      let pending;
      try { pending = f(COUNTER_URL + path, init); } catch { finish(null); return; }
      Promise.resolve(pending).then(res => {
        if (!res || !res.ok) return finish(null);
        return Promise.resolve(res.json()).then(finish, () => finish(null));
      }, () => finish(null));
    });
  }

  /** 先記旗標再送。回傳 Promise<"sent"|"already"|"skipped"> */
  function report(path, flag, value, opts) {
    if (!enabled(opts)) return Promise.resolve("skipped");
    const storage = storageOf(opts);
    try {
      if (!storage || storage.getItem(flag) === value) return Promise.resolve(storage ? "already" : "skipped");
      storage.setItem(flag, value);
      if (storage.getItem(flag) !== value) return Promise.resolve("skipped");
    } catch {
      return Promise.resolve("skipped");   // 記不住旗標就不送
    }
    return request(path, "POST", opts).then(() => "sent");
  }

  function reportVisit(opts = {}) {
    return report("/visit", VISIT_FLAG, "1", opts);
  }

  /** 匿名作答紀錄（一行 JSON 文字）裡的 record_id；沒有或格式不對回傳 null */
  function recordIdOf(recordText) {
    try {
      const id = JSON.parse(recordText).record_id;
      return typeof id === "string" && /^[0-9a-f]{8,64}$/.test(id) ? id : null;
    } catch {
      return null;
    }
  }

  /** 結果頁顯示一次作答的結果時呼叫；同一個 record_id 只送一次 */
  function reportDone(recordText, opts = {}) {
    const id = recordIdOf(recordText);
    return id ? report("/done", DONE_FLAG, id, opts) : Promise.resolve("skipped");
  }

  /** 合理的人次：0 以上的整數（太大當壞資料） */
  function validCount(n) {
    return Number.isSafeInteger(n) && n >= 0 && n < MAX_COUNT ? n : null;
  }

  /** 讀兩個數字。回傳 Promise<{visits, done}|null>（null＝不顯示） */
  function fetchCounts(opts = {}) {
    if (!enabled(opts)) return Promise.resolve(null);
    return request("/count", "GET", opts).then(data => {
      const visits = validCount(data && data.visits), done = validCount(data && data.done);
      return visits === null || done === null ? null : {visits, done};
    });
  }

  function thousands(n) {
    return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  }

  function label(counts) {
    return `已有 ${thousands(counts.visits)} 人次來訪，${thousands(counts.done)} 人次做完測驗`;
  }

  /** 首頁：先送來訪，再讀數字；讀到合理的數字才把那一行顯示出來。回傳 Promise<boolean>（有沒有顯示） */
  function showOnHome(node, opts = {}) {
    if (!node || !enabled(opts)) return Promise.resolve(false);
    return reportVisit(opts).then(() => fetchCounts(opts)).then(counts => {
      if (!counts) return false;
      node.textContent = label(counts);
      node.hidden = false;
      return true;
    }).catch(() => false);
  }

  const Counter = {COUNTER_URL, SITE_ORIGIN, VISIT_FLAG, DONE_FLAG, TIMEOUT_MS, enabled, reportVisit, reportDone, recordIdOf,
    fetchCounts, label, showOnHome};
  if (typeof module === "object" && module.exports) module.exports = Counter;
  if (typeof window === "object" && typeof document === "object") {
    window.deptMatchCounter = Counter;
    const start = () => showOnHome(document.getElementById("visitor-count"));
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
    else start();
  }
})();
