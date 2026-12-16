"""科系方向配對測驗的作答流程（本機測試版 server.py 與網頁版 web_api.py 共用）。

這裡只管「一份作答」怎麼往下走：開始、送出一頁、返回、自選方向、看結果、留匿名紀錄。
本機版把 Attempt 放在伺服器記憶體；網頁版用 to_state()/from_state() 存在瀏覽器分頁的 sessionStorage。
"""
import json
import math
import secrets
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import score16_engine as engine


STAGES = {
    "s1_cards": "第一段・喜歡和會做的事", "subjects": "高中科目", "likes": "喜好清單",
    "confidence": "有沒有把握", "traits": "做事風格與在乎的事", "costs": "工作常會遇到的事",
    "s2_cards": "第二段・再細看一點", "s2_pref": "第二段・生活和做事的方式",
    "s2_t2": "第二段・挑一挑", "s2_extra": "第二段・航海飛行細看",
    "s3_cards": "第三段・同一群裡再細看",
}
ELAPSED_MAX_MS = 3_600_000   # 每頁作答毫秒數的合理上限；超出或不是數字就當作沒有
# 結果頁 14 張方向卡可以自選續答的結果類型（引擎只在沒有方向列出、也不是看不懂太多時採用自選方向）。
SELF_SELECT_TYPES = ("undifferentiated", "all_low")
RECORD_FILE = "answers_v1.2.jsonl"


def valid_elapsed(value):
    """每頁作答毫秒數：數字且在 0 到 ELAPSED_MAX_MS 之間才收；不合法回傳 None（不讓作答失敗）。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return value if 0 <= value <= ELAPSED_MAX_MS else None


class BadRequest(Exception):
    pass


def question(item_id):
    """題目畫面資料一律直接用引擎 render_item() 的輸出。"""
    return engine.render_item(item_id)


def page_for(session):
    batch = engine.next_items(session)
    return {
        "done": batch["stage"] == "END", "stage_code": batch["stage"],
        "stage": STAGES.get(batch["stage"], ""), "answered": batch["answered"],
        "remaining_estimate": batch["remaining_estimate"], "intro": batch["intro_text"],
        "heading": batch["heading"], "items": [question(i) for i in batch["items"]],
    }


def result_for(session):
    # 測試版列出每個列出科系群的全部可見系（不裁成樣張的 8 個）。
    return engine.brief_result(engine.strip_debug(engine.build_result(session)), n_units=None)


class Attempt:
    def __init__(self):
        self.answers = {}
        self.self_selected = []
        self.timing = {}   # (stage_code, 題號) → {stage, n_items, ms, visits}；v1.9 交給引擎判答太快提醒
        self.page = page_for(self.session())
        self.history = []
        self.revision = 0
        self.record_id = secrets.token_hex(8)
        self.record_revision = 0

    def timing_list(self):
        """每頁作答時間清單（紀錄與引擎共用同一份格式：stage、n_items、seconds、visits）。"""
        return [dict(stage=x["stage"], n_items=x["n_items"], seconds=round(x["ms"] / 1000, 1),
                     visits=x["visits"]) for x in self.timing.values()]

    def record_entry(self):
        """匿名作答紀錄的一行 JSON（本機版寫進 records/、網頁版給學生自己下載的就是這一行）。"""
        session = self.session()
        record = {**engine.record_payload(session), "record_id": self.record_id,
                  "revision": self.record_revision, "timing": session["timing"],
                  "finished_at": datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%dT%H:%M")}
        return json.dumps(record, ensure_ascii=False) + "\n"

    def record(self, directory):
        """送出作答或自選方向後到達結果才存檔；重看歷史頁不重複寫。"""
        try:
            line = self.record_entry()
            directory.mkdir(parents=True, exist_ok=True)
            with (directory / RECORD_FILE).open("a", encoding="utf-8") as f:
                f.write(line)
        except OSError as exc:
            print(f"匿名作答存檔失敗：{exc}", file=sys.stderr)
        else:
            self.record_revision += 1

    def session(self, answers=None, selected=None):
        return {"answers": dict(self.answers if answers is None else answers),
                "self_selected": list(self.self_selected if selected is None else selected),
                "timing": self.timing_list()}

    def _push(self, answers, selected, values):
        following = page_for(self.session(answers, selected))
        self.history.append((self.answers, self.self_selected, self.page, values))
        self.answers, self.self_selected, self.page = answers, selected, following
        self.revision += 1

    def submit(self, values, elapsed_ms=None):
        items = self.page["items"]
        if not items or not isinstance(values, dict) or set(values) != {q["item_id"] for q in items}:
            raise BadRequest("請回答本頁的每一題，再按下一頁。")
        for q in items:
            if not engine.valid_answer(q["item_id"], values[q["item_id"]]):
                raise BadRequest("答案不在這一題的選項中，請重新選擇。")
        elapsed = valid_elapsed(elapsed_ms)
        if elapsed is not None:
            key = (self.page["stage_code"], tuple(q["item_id"] for q in items))
            slot = self.timing.setdefault(key, dict(stage=self.page["stage_code"], n_items=len(items), ms=0, visits=0))
            slot["ms"] += elapsed
            slot["visits"] += 1
        self._push({**self.answers, **values}, self.self_selected, values)

    def select(self, directions):
        if not self.page["done"]:
            raise BadRequest("這份測驗還沒答完。")
        result = result_for(self.session())
        if result["result_type"] not in SELF_SELECT_TYPES:
            raise BadRequest("這份結果不能再挑方向細看。")
        codes = [c["direction_code"] for c in result["direction_cards"]]
        if (not isinstance(directions, list) or not 1 <= len(directions) <= result["self_select_max"]
                or len(set(map(str, directions))) != len(directions)
                or any(not isinstance(d, str) or d not in codes for d in directions)):
            raise BadRequest("請從方向卡片中挑 1 到 %d 個方向。" % result["self_select_max"])
        self._push(self.answers, sorted(directions), {})

    def back(self):
        if not self.history:
            raise BadRequest("這是第一頁，沒有上一頁。")
        self.answers, self.self_selected, self.page, previous = self.history.pop()
        self.revision += 1
        return previous

    def to_state(self):
        """整份作答狀態轉成可以 JSON 化的 dict（網頁版存在瀏覽器分頁裡）。"""
        return {"answers": self.answers, "self_selected": self.self_selected,
                "timing": [[stage, list(ids), slot] for (stage, ids), slot in self.timing.items()],
                "page": self.page, "history": [list(h) for h in self.history], "revision": self.revision,
                "record_id": self.record_id, "record_revision": self.record_revision}

    @classmethod
    def from_state(cls, state):
        attempt = cls.__new__(cls)
        attempt.answers, attempt.self_selected = state["answers"], state["self_selected"]
        attempt.timing = {(stage, tuple(ids)): slot for stage, ids, slot in state["timing"]}
        attempt.page, attempt.history = state["page"], [tuple(h) for h in state["history"]]
        attempt.revision, attempt.record_id = state["revision"], state["record_id"]
        attempt.record_revision = state["record_revision"]
        return attempt


def call(sessions, path, data, on_finish):
    """/api/start、page、answer、back、select、result 的共用處理；sessions 是 作答識別碼 → Attempt。

    送出作答或自選方向後到達結果時呼叫 on_finish(attempt)（本機版寫檔、網頁版交給學生下載）。
    """
    sid = data.get("id")
    if path == "/api/start":
        sid = secrets.token_urlsafe(24)
        attempt = sessions[sid] = Attempt()
    elif not isinstance(sid, str) or sid not in sessions:
        raise BadRequest("找不到這份作答，請回首頁重新開始。")
    else:
        attempt = sessions[sid]
    if path == "/api/result":
        if not attempt.page["done"]:
            raise BadRequest("這份測驗還沒答完。")
        return result_for(attempt.session())
    if "revision" in data and data["revision"] != attempt.revision:
        raise BadRequest("這一頁已經送出或返回過了。")
    previous = {}
    if path == "/api/answer":
        attempt.submit(data.get("answers"), data.get("elapsed_ms"))
    elif path == "/api/select":
        attempt.select(data.get("directions"))
    elif path == "/api/back":
        previous = attempt.back()
    if path in ("/api/answer", "/api/select") and attempt.page["done"]:
        on_finish(attempt)
    return {**attempt.page, "id": sid, "revision": attempt.revision,
            "can_back": bool(attempt.history), "previous_answers": previous}
