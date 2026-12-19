"use strict";
// 題目畫面一律照計分引擎 render_item() 給的文字與選項產生，不另外組量尺文字。
const byId = id => document.getElementById(id);
const RADIO_KINDS = new Set(["T1", "T7", "LIKE", "PREF", "T6", "T5", "T3"]);
let page;
let busy = false;
const rankState = {};

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === false || value == null) continue;
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children);
  return node;
}

function radio(name, value, label, cls) {
  return el("label", {class: "opt " + (cls || "")},
    el("input", {type: "radio", name, value: JSON.stringify(value)}),
    el("span", {text: label}));
}

function checked(name) {
  const input = document.querySelector(`input[name="${name}"]:checked`);
  return input ? JSON.parse(input.value) : undefined;
}

function unclearRadio(q) {
  return el("div", {class: "unclear"}, radio("q-" + q.item_id, q.unclear.value, q.unclear.label, "opt-unclear"));
}

function unclearBox(q) {
  return el("div", {class: "unclear"}, el("label", {class: "opt opt-unclear"},
    el("input", {type: "checkbox", name: "u-" + q.item_id, "data-unclear": q.item_id}),
    el("span", {text: q.unclear.label})));
}

function scaleRow(q, cls) {
  return el("div", {class: "scale " + (cls || "")}, ...q.scale.map(o => radio("q-" + q.item_id, o.value, o.label,
    o.value === 3 ? "opt-mid" : "")));
}

function renderRadioItem(q, field) {
  if (q.kind === "T5" || q.kind === "T3") {
    const left = el("p", {class: "side side-l", id: "l-" + q.item_id},
      el("span", {class: "side-tag", text: "左邊"}), q.left);
    const right = el("p", {class: "side side-r", id: "r-" + q.item_id},
      el("span", {class: "side-tag", text: "右邊"}), q.right);
    field.setAttribute("aria-describedby", left.id + " " + right.id);
    field.append(el("div", {class: "lr"}, left, scaleRow(q, "scale-lr"), right));
  } else {
    field.append(scaleRow(q));
  }
  const extras = el("div", {class: "extras"});
  for (const o of q.extra || []) extras.append(radio("q-" + q.item_id, o.value, o.label, "opt-extra"));
  extras.append(unclearRadio(q));
  field.append(extras);
  if (q.followup) {
    const follow = el("fieldset", {class: "followup", id: "f-" + q.item_id, hidden: true},
      el("legend", {text: q.followup.prompt}),
      el("div", {class: "scale scale-3"}, ...q.followup.options.map(o => radio("f-" + q.item_id, o.value, o.label))));
    field.append(follow);
  }
}

function renderRank(q, field) {
  rankState[q.item_id] = [];
  const list = el("div", {class: "rank", role: "group", "aria-label": q.stem});
  for (const c of q.choices) {
    list.append(el("button", {type: "button", class: "rank-btn", "data-rank": q.item_id, "data-code": c.code,
      "aria-pressed": "false"}, el("span", {class: "badge", "aria-hidden": "true"}), el("span", {class: "rank-label", text: c.label}),
      el("span", {class: "vh rank-sr"})));
  }
  field.append(list, el("p", {class: "rank-status", id: "rs-" + q.item_id, "aria-live": "polite"}), unclearBox(q));
}

function renderPick(q, field) {
  const step = (n, title, prefix) => el("fieldset", {class: "t2-step", id: `${prefix}-${q.item_id}`, hidden: n === 2},
    el("legend", {}, el("span", {class: "step-no", text: `第 ${n} 步`}), title),
    el("div", {class: "t2-opts"}, ...q.t2_options.map(o => radio(`${prefix}-${q.item_id}`, o.group, o.label)),
      radio(`${prefix}-${q.item_id}`, "same", q.t2_same, "opt-same")));
  field.append(step(1, q.t2_steps[0], "m"), step(2, q.t2_steps[1], "s"), unclearBox(q));
}

function renderItem(q, number) {
  const legend = el("legend", {}, el("span", {class: "qno", text: number + "."}));
  if (q.kind === "T1") legend.append(el("span", {class: "cue"},
    el("span", {class: q.ask === "喜歡" ? "cue-like" : "cue-do", text: q.prompt})));
  legend.append(el("span", {class: "stem", text: q.stem}));
  const field = el("fieldset", {class: "q q-" + q.kind, id: "q-" + q.item_id, "data-item": q.item_id}, legend);
  if (RADIO_KINDS.has(q.kind)) renderRadioItem(q, field);
  else if (q.kind === "T4") renderRank(q, field);
  else if (q.kind === "T2") renderPick(q, field);
  return field;
}

// 區塊標題已是科目名稱；列標題只顯示冒號後的問句，科目前綴留給輔助科技讀。
function rowLegend(stem) {
  const cut = stem.indexOf("：");
  if (cut < 0) return el("legend", {text: stem});
  return el("legend", {}, el("span", {class: "vh", text: stem.slice(0, cut + 1)}), stem.slice(cut + 1));
}

function subjectBlocks(items, previous) {
  const groups = new Map();
  for (const q of items) {
    if (!groups.has(q.subject)) groups.set(q.subject, []);
    groups.get(q.subject).push(q);
  }
  return Array.from(groups, ([subject, pair]) => {
    const block = el("fieldset", {class: "subject"}, el("legend", {text: subject}));
    const skip = pair[0].extra.find(o => o.value === "U");
    const toggle = el("input", {type: "checkbox", "data-subject-toggle": true});
    for (const q of pair) {
      const row = el("fieldset", {class: "subject-row", id: "q-" + q.item_id, "data-item": q.item_id},
        rowLegend(q.stem), scaleRow(q), unclearRadio(q));
      // 經 API 送來的兩列也可能只有其中一題是 U；返回時保留各題的原值。
      if (previous[q.item_id] === skip.value) {
        row.dataset.skipped = skip.value;
        row.append(el("span", {class: "skip-note", text: skip.label}));
      }
      block.append(row);
    }
    const skipped = block.querySelectorAll("[data-skipped]").length;
    toggle.checked = skipped === pair.length;
    toggle.indeterminate = skipped > 0 && !toggle.checked;
    for (const row of block.querySelectorAll(".subject-row")) row.disabled = toggle.checked;
    block.append(el("label", {class: "opt opt-extra subject-toggle"}, toggle, el("span", {text: skip.label})));
    return block;
  });
}

// ---- 讀值與還原 ----
function valueOf(q) {
  const id = q.item_id;
  if (q.kind === "SUBJ" && byId("q-" + id).dataset.skipped) return "U";
  if (q.kind === "T4") {
    if (document.querySelector(`[name="u-${id}"]`).checked) return "?";
    return rankState[id].length ? [...rankState[id]] : undefined;
  }
  if (q.kind === "T2") {
    if (document.querySelector(`[name="u-${id}"]`).checked) return "?";
    const most = checked("m-" + id), least = checked("s-" + id);
    return most !== undefined && least !== undefined ? {most, least} : undefined;
  }
  const value = checked("q-" + id);
  if (value === "N" && q.followup) return checked("f-" + id);   // 沒答追問 → 還不能送出
  return value;
}

function setRadio(name, value) {
  for (const input of document.querySelectorAll(`input[name="${name}"]`)) input.checked = JSON.parse(input.value) === value;
}

function restore(q, value) {
  if (value === undefined) return;
  const id = q.item_id;
  if (q.kind === "T4") {
    if (value === "?") document.querySelector(`[name="u-${id}"]`).checked = true;
    else rankState[id] = [...value];
  } else if (q.kind === "T2") {
    if (value === "?") document.querySelector(`[name="u-${id}"]`).checked = true;
    else { setRadio("m-" + id, value.most); setRadio("s-" + id, value.least); }
  } else if (q.followup && ["N", "N-", "N0", "N+"].includes(value)) {
    setRadio("q-" + id, "N");
    if (value !== "N") setRadio("f-" + id, value);
  } else {
    setRadio("q-" + id, value);
  }
  sync(q);
}

// ---- 互動後的畫面同步 ----
function sync(q) {
  const id = q.item_id;
  if (q.followup) {
    const box = byId("f-" + id), open = checked("q-" + id) === "N";
    box.hidden = !open;
    if (!open) setRadio("f-" + id, undefined);
  }
  if (q.kind === "T4") {
    const picks = rankState[id];
    for (const button of document.querySelectorAll(`[data-rank="${id}"]`)) {
      const rank = picks.indexOf(button.dataset.code) + 1;
      button.setAttribute("aria-pressed", String(rank > 0));
      button.querySelector(".badge").textContent = rank ? `第 ${rank}` : "";
      button.querySelector(".rank-sr").textContent = rank ? `，目前第 ${rank}` : "";
      button.disabled = !rank && picks.length >= q.pick;
    }
    const names = picks.map((code, i) => `第 ${i + 1} ${q.choices.find(c => c.code === code).label}`);
    byId("rs-" + id).textContent = `已選 ${picks.length} 項，最多 ${q.pick} 項` + (names.length ? `：${names.join("、")}。` : "。")
      + (picks.length ? "再點一次可以取消。" : "");
  }
  if (q.kind === "T2") {
    const most = checked("m-" + id);
    byId("s-" + id).hidden = most === undefined;
    for (const input of document.querySelectorAll(`input[name="s-${id}"]`)) {
      const same = JSON.parse(input.value) !== "same" && JSON.parse(input.value) === most;
      if (same && input.checked) input.checked = false;
      input.disabled = same;
      input.closest("label").classList.toggle("is-most", same);
    }
  }
}

function findItem(id) {
  return page.items.find(q => q.item_id === id);
}

function pending() {
  return page.items.filter(q => valueOf(q) === undefined);
}

function updateButtons() {
  byId("start").disabled = busy || !byId("privacy").textContent;
  byId("back").disabled = busy || !page?.can_back;
  const left = page ? pending() : [];
  byId("next").disabled = busy || !page || left.length > 0;
  if (page) {
    const missing = page.stage_code === "subjects"
      ? [...new Set(left.map(q => q.subject))].join("、")
      : "第 " + left.slice(0, 6).map(q => page.items.indexOf(q) + 1).join("、") + (left.length > 6 ? "…" : "") + " 題";
    byId("status").textContent = left.length ? `本頁還有 ${left.length} 題沒回答完（${missing}）。`
      : "本頁都回答了，可以按「下一頁」。";
  }
}

/* ---- 故事插畫：每一段只在「這次作答第一次進到這一段的那一頁」出現（按上一頁回到那一頁也照樣出現） ----
   段落照引擎的 stage_code：s3_* 是第三段、s2_* 是第二段，其他（s1_cards、subjects、likes、confidence、traits、costs）是第一段。
   第二、三段在各方向之間會交錯出現，所以記下每一段第一次出現的那一頁（stage_code＋第一題代碼＋已回答題數），存在這個分頁裡。 */
const STORIES = {
  1: ["story_lost.jpg", "不知道要往哪裡走，很正常。先從你喜歡什麼開始。"],
  2: ["story_lighthouse.jpg", "遠方的燈亮了。再多說一點，路會更清楚。"],
  3: ["story_map.jpg", "攤開地圖，慢慢看有哪些路可以走。"],
};
const storySeen = {};
function storySection(code) {
  return code.startsWith("s3_") ? 3 : code.startsWith("s2_") ? 2 : 1;
}
function storyFor(p) {
  const section = storySection(p.stage_code), key = `${p.stage_code}|${p.items[0]?.item_id}|${p.answered}`;
  const storeKey = "dept-match:story:" + p.id;
  let seen = storySeen[storeKey];
  if (!seen) {
    try { seen = JSON.parse(sessionStorage.getItem(storeKey)) || {}; } catch { seen = {}; }
    storySeen[storeKey] = seen;
  }
  if (!(section in seen)) {
    seen[section] = key;
    try { sessionStorage.setItem(storeKey, JSON.stringify(seen)); } catch { /* 存不了就只記在這一頁 */ }
  }
  return seen[section] === key ? STORIES[section] : null;
}
function showStory() {
  const story = storyFor(page);
  byId("story").hidden = !story;
  if (story) {
    byId("story-img").src = story[0];
    byId("story-text").textContent = story[1];
  }
}

/* 這一頁從顯示到送出的毫秒數（只存不判定）；返回上一頁再送出時也照送 */
let pageShownAt = 0;

function showPage() {
  pageShownAt = performance.now();
  byId("welcome").hidden = true;
  byId("quiz").hidden = false;
  showStory();
  byId("stage").textContent = page.stage;
  byId("progress").textContent = `已回答 ${page.answered} 題　含本頁約剩 ${page.remaining_estimate} 題`;
  byId("intro").textContent = page.intro;
  byId("intro").hidden = !page.intro;
  byId("heading").textContent = page.heading;
  byId("heading").hidden = !page.heading;
  const questions = byId("questions");
  questions.replaceChildren(...(page.stage_code === "subjects"
    ? subjectBlocks(page.items, page.previous_answers) : page.items.map((q, i) => renderItem(q, i + 1))));
  for (const q of page.items) {
    sync(q);
    restore(q, page.previous_answers[q.item_id]);
  }
  history.replaceState(null, "", "?" + new URLSearchParams({id: page.id}));
  byId("stage").focus();
  window.scrollTo(0, 0);
}

async function request(path, body) {
  if (busy) return;
  busy = true;
  updateButtons();
  byId("error").textContent = "";
  try {
    const data = await callApi(path, body);
    if (data.done) {
      if (path === "page" && location.hash === "#back") {
        busy = false;
        await request("back", {id: data.id, revision: data.revision});
        return;
      }
      location.replace("result.html?" + new URLSearchParams({id: data.id}));
      return;
    }
    page = data;
    showPage();
  } catch (error) {
    byId("error").textContent = error instanceof TypeError
      ? API_TEXT.offline : error.message;
    byId("error").scrollIntoView({block: "nearest"});
  } finally {
    busy = false;
    updateButtons();
  }
}

function answers() {
  return Object.fromEntries(page.items.map(q => [q.item_id, valueOf(q)]));
}

byId("start").addEventListener("click", () => request("start", {}));
byId("questions").addEventListener("change", event => {
  const block = event.target.closest(".subject");
  if (block) {
    const toggle = block.querySelector("[data-subject-toggle]");
    if (event.target === toggle) {
      for (const row of block.querySelectorAll(".subject-row")) {
        row.disabled = toggle.checked;
        row.querySelector(".skip-note")?.remove();
        if (toggle.checked) {
          row.dataset.skipped = "U";
          setRadio("q-" + row.dataset.item, undefined);
        } else {
          delete row.dataset.skipped;
        }
      }
    } else {
      const row = event.target.closest(".subject-row");
      delete row.dataset.skipped;
      row.querySelector(".skip-note")?.remove();
      toggle.indeterminate = Boolean(block.querySelector("[data-skipped]"));
    }
    updateButtons();
    return;
  }
  const field = event.target.closest("[data-item]");
  if (!field) return;
  const q = findItem(field.dataset.item);
  if (event.target.dataset.unclear) {
    if (event.target.checked) {
      if (q.kind === "T4") rankState[q.item_id] = [];
      if (q.kind === "T2") { setRadio("m-" + q.item_id, undefined); setRadio("s-" + q.item_id, undefined); }
    }
  } else if (q.kind === "T2") {
    document.querySelector(`[name="u-${q.item_id}"]`).checked = false;
  }
  sync(q);
  updateButtons();
});
byId("questions").addEventListener("click", event => {
  const button = event.target.closest("[data-rank]");
  if (!button) return;
  const q = findItem(button.dataset.rank), picks = rankState[q.item_id], code = button.dataset.code;
  const at = picks.indexOf(code);
  if (at >= 0) picks.splice(at, 1);
  else if (picks.length < q.pick) picks.push(code);
  document.querySelector(`[name="u-${q.item_id}"]`).checked = false;
  sync(q);
  updateButtons();
});
byId("quiz").addEventListener("submit", event => {
  event.preventDefault();
  if (!byId("next").disabled) request("answer", {id: page.id, revision: page.revision, answers: answers(),
                                          elapsed_ms: Math.round(performance.now() - pageShownAt)});
});
byId("back").addEventListener("click", () => request("back", {id: page.id, revision: page.revision}));

// 從結果頁挑方向續答，或作答中重新整理：網址帶作答識別碼就接著上次的頁面。
const resumeId = new URLSearchParams(location.search).get("id");
async function loadPrivacy() {
  try {
    byId("privacy").textContent = (await callApi("privacy")).privacy;
    updateButtons();
  } catch {
    byId("error").textContent = API_TEXT.privacy;
  }
}
loadPrivacy();
if (resumeId) request("page", {id: resumeId});
