"use strict";
// 網頁版：在瀏覽器裡用 Pyodide 跑和本機測試版同一套 Python 作答流程（app/web_api.py → tester/quiz_flow.py）。
// 作答狀態只存在這個分頁的 sessionStorage，關掉分頁就清掉；不會把作答送到任何伺服器（來客計數只送「+1」，見 counter.js）。
const API_TEXT = {
  offline: "測驗程式沒有載入成功，請按「重新整理再試一次」。",
  privacy: "測驗程式沒有載入成功，請按「重新整理再試一次」。",
  result: "測驗程式沒有載入成功，請按「重新整理再試一次」。",
};
const APP_FILES = [
  "data/grouping/class_to_subbranch_v0.2.csv",
  "data/grouping/dept_classes_v0.7.csv",
  "data/grouping/dept_groups_v0.7.csv",
  "data/grouping/directions_v0.7.csv",
  "data/grouping/group_intro_v0.7.csv",
  "data/grouping/subbranches_v0.2.csv",
  "data/grouping/units_grouped_v0.7.csv",
  "data/items/group_trait_v0.3.csv",
  "data/items/result_texts_v0.3.csv",
  "data/items_v2/bank_v1.2_costs.csv",
  "data/items_v2/bank_v1.2_sea_air.csv",
  "data/items_v2/bank_v1.2_stage1.csv",
  "data/items_v2/bank_v1.2_stage2.csv",
  "data/items_v2/fixed_texts_v1.2.csv",
  "data/items_v2/group_costs_v1.1.csv",
  "data/items_v2/likes_v1.2.csv",
  "data/items_v2/starter_steps_v1.0.csv",
  "data/items_v2/subjects_v1.2.csv",
  "data/items_v3/bank_v1.3_stage3_A.csv",
  "data/items_v3/bank_v1.3_stage3_B.csv",
  "data/items_v3/bank_v1.3_stage3_C.csv",
  "data/items_v3/bank_v1.3_stage3_D.csv",
  "data/items_v3/bank_v1.3_stage3_pilot.csv",
  "data/web/school_county_114.csv",
  "scripts/score16_engine.py",
  "tester/quiz_flow.py",
  "web_api.py",
];
const STATE_KEY = "dept-match:state", RECORD_KEY = "dept-match:record";
const BOOT_TEXT = {
  loading: "正在準備測驗，第一次打開大約要等幾秒到十幾秒…",
  failed: "測驗程式沒有載入成功。可能是網路斷了，或是瀏覽器版本太舊（請改用最新版的 Chrome、Edge、Safari 或 Firefox）。",
  reload: "重新整理再試一次",
  old: "這個瀏覽器太舊，請改用新版 Chrome、Edge、Safari 或 Firefox。",
};
// 不支援 JavaScript 模組的舊瀏覽器：頁首的 <script nomodule> 會設這個旗標並顯示說明，這裡就不再載入
const TOO_OLD = window.deptMatchTooOld === true;
if (TOO_OLD) for (const key of Object.keys(API_TEXT)) API_TEXT[key] = BOOT_TEXT.old;

const store = {
  get(key) { try { return sessionStorage.getItem(key); } catch { return null; } },
  set(key, value) { try { sessionStorage.setItem(key, value); } catch { /* 分頁不能存時，作答只留在這一頁 */ } },
  remove(key) { try { sessionStorage.removeItem(key); } catch { /* 同上 */ } },
};

// ---- 載入中與載入失敗的提示（螢幕報讀軟體讀得到） ----
const boot = document.createElement("div");
boot.className = "boot";
boot.setAttribute("role", "status");
boot.append(Object.assign(document.createElement("p"), {className: "boot-msg", textContent: BOOT_TEXT.loading}));
function placeBoot() {
  // 首頁放在「開始作答」正上方（#welcome 的按鈕區）；結果頁放在 #app 最前面
  const host = document.querySelector("#welcome .launch") || document.getElementById("welcome") || document.getElementById("app");
  if (host && !boot.isConnected) host.prepend(boot);
}
if (TOO_OLD) { /* 不放載入提示 */ }
else if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", placeBoot);
else placeBoot();

function showBootError() {
  placeBoot();
  boot.classList.add("boot-error");
  boot.querySelector(".boot-msg").textContent = BOOT_TEXT.failed;
  const button = Object.assign(document.createElement("button"), {type: "button", className: "boot-reload",
    textContent: BOOT_TEXT.reload});
  button.addEventListener("click", () => location.reload());
  boot.append(button);
}

async function loadApp() {
  if (typeof WebAssembly !== "object") throw new Error("這個瀏覽器不支援 WebAssembly");
  const base = new URL(".", document.currentScript ? document.currentScript.src : location.href);
  const files = Promise.all(APP_FILES.map(async name => {
    const response = await fetch(new URL("app/" + name, base));
    if (!response.ok) throw new Error(`讀不到 app/${name}（${response.status}）`);
    return [name, new Uint8Array(await response.arrayBuffer())];
  }));
  const {loadPyodide} = await import(new URL("pyodide/pyodide.mjs", base).href);
  const pyodide = await loadPyodide({indexURL: new URL("pyodide/", base).href});
  for (const [name, bytes] of await files) {
    const path = "/app/" + name;
    pyodide.FS.mkdirTree(path.slice(0, path.lastIndexOf("/")));
    pyodide.FS.writeFile(path, bytes);
  }
  pyodide.runPython("import sys; sys.dont_write_bytecode = True; sys.path.insert(0, '/app')");
  return pyodide.pyimport("web_api");
}

const app = TOO_OLD ? Promise.resolve(null) : loadApp().then(webApi => {
  boot.remove();
  return webApi;
}, error => {
  console.error("測驗程式載入失敗：", error);
  showBootError();
  return null;
});

// path：start、page、answer、back、select、result、privacy；成功回傳資料，失敗丟出 Error（載入失敗時是 TypeError）。
async function callApi(path, body = {}) {
  const webApi = await app;
  if (!webApi) throw new TypeError(API_TEXT.offline);
  let reply;
  try {
    reply = JSON.parse(webApi.handle(path, JSON.stringify(body), store.get(STATE_KEY)));
  } catch (error) {
    console.error("作答流程處理失敗：", error);
    throw new Error("處理作答時出了問題，請重新整理再試一次。");
  }
  if (reply.status !== 200) throw new Error(reply.body.error);
  if (path === "start") store.remove(RECORD_KEY);
  if (reply.state) store.set(STATE_KEY, reply.state);
  if (reply.record) store.set(RECORD_KEY, reply.record);
  if (path === "result") setTimeout(() => {
    addRecordDownload();
    // 來客計數（counter.js，只在正式網站啟用）：同一次作答（同一個 record_id）只算一次「做完」
    if (window.deptMatchCounter) window.deptMatchCounter.reportDone(store.get(RECORD_KEY));
  });
  return reply.body;
}

// ---- 結果頁：學生自己按才下載匿名作答紀錄（和本機測試版寫進 records/ 的同一行 JSON） ----
function addRecordDownload() {
  const record = store.get(RECORD_KEY);
  const footer = document.querySelector("footer.about");
  if (!record || !footer || document.getElementById("record-dl")) return;
  const box = Object.assign(document.createElement("section"), {className: "wrap record-dl", id: "record-dl"});
  box.setAttribute("aria-label", "作答紀錄");
  const button = Object.assign(document.createElement("button"), {type: "button", className: "go",
    textContent: "下載這次的作答紀錄（匿名）"});
  box.append(button, Object.assign(document.createElement("p"), {className: "record-note",
    textContent: "想幫忙改進這份測驗，可以把這個檔案傳給請你試用的人。"}));
  button.addEventListener("click", () => {
    const text = store.get(RECORD_KEY) || record, {record_id, revision} = JSON.parse(text);
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([text], {type: "application/json"}));
    link.download = `作答紀錄_${record_id}_${revision}.json`;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  });
  footer.before(box);
}
