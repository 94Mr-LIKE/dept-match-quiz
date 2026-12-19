"""網頁版（GitHub Pages）在瀏覽器的 Pyodide 裡跑的作答介面。

和本機測試版 server.py 走同一套 quiz_flow.call()；差別只有：
- 作答狀態不放伺服器記憶體，每次呼叫都從瀏覽器分頁的 sessionStorage 讀回、處理完再交回去存。
- 到達結果時不寫檔，把同一行匿名紀錄交給頁面，學生自己按按鈕才會下載。
- 隱私告知換成網頁版的版本；學校縣市等資料讀建置時去掉個資欄位的精簡檔。
"""
import json
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP / "tester"))
import quiz_flow as flow
from quiz_flow import engine

WEB_PRIVACY = ("這份測驗不用登入，也不會問你的名字或聯絡方式。你的作答只在你自己的瀏覽器裡計算，不會傳到別的地方，"
               "關掉分頁就清掉了。每一頁作答花了多少時間也只留在這個分頁裡，用來在答得很快時提醒你結果先當參考。"
               "這個網頁放在 GitHub 上，GitHub 會像一般網站一樣留下連線紀錄（例如網路位址）。"
               "另外，這個網頁會在你打開時把「來訪人次」加 1、做完時把「做完人次」加 1；送出去的只有「加 1」，"
               "不含你的作答，計數程式也不會記下你是誰。計數服務放在 Cloudflare，Cloudflare 和 GitHub 一樣，"
               "會像一般網站看到連線資訊（例如網路位址）。")
SCHOOLS = APP / "data" / "web" / "school_county_114.csv"   # 由 scripts/build_web.py 產生，只留學校代碼、公私立、體制、縣市別
STATEFUL = ("start", "answer", "back", "select", "page")

engine.configure({"schools": SCHOOLS})
engine.FIXED_TEXT["privacy"] = WEB_PRIVACY
# 公開試用版不含薪資資料：不放薪資檔，結果也不加薪資區（attach_salary 只加 "salary" 欄，不碰計分）
engine.attach_salary = lambda res: res
engine.bank()


def handle(path, body_json, state_json):
    """處理一次呼叫（path 是 start、page、answer、back、select、result、privacy）；回傳 JSON 字串 {status, body, state?, record?}。

    state 是要存回 sessionStorage 的作答狀態；record 是到達結果時的匿名紀錄（一行 JSON 文字）。
    """
    data = json.loads(body_json or "{}")
    if not isinstance(data, dict):
        data = {}
    sessions = {}
    if state_json:
        saved = json.loads(state_json)
        sessions[saved["sid"]] = flow.Attempt.from_state(saved["attempt"])
    finished = []
    out = {}
    try:
        if path == "privacy":
            body = {"privacy": engine.FIXED_TEXT["privacy"]}
        else:
            body = flow.call(sessions, "/api/" + path, data, finished.append)
    except flow.BadRequest as exc:
        return json.dumps({"status": 400, "body": {"error": str(exc)}}, ensure_ascii=False)
    if finished:
        attempt = finished[-1]
        out["record"] = attempt.record_entry()
        attempt.record_revision += 1
    if path in STATEFUL:
        sid = body["id"]
        out["state"] = json.dumps({"sid": sid, "attempt": sessions[sid].to_state()}, ensure_ascii=False)
    return json.dumps({"status": 200, "body": body, **out}, ensure_ascii=False)
