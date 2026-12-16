"""科系方向配對測驗 v1.2：興趣卡、學科、科系群與學生結果。"""
import copy
import csv
import itertools
import math
import os
import random
import re
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ENGINE_VERSION = "score16_engine v1.9 (2026-12-16)"
ROOT = str(Path(__file__).resolve().parents[1])
BRANCH_TABLE_VERSION = "v0.2"       # 分支表與科系類歸屬表的版本（v0.2 到了就改這裡）
PATHS = {k: os.path.join(ROOT, "data", v + ".csv") for k, v in {
    "subbranches": f"grouping/subbranches_{BRANCH_TABLE_VERSION}",
    "class_branch": f"grouping/class_to_subbranch_{BRANCH_TABLE_VERSION}",
    "stage1": "items_v2/bank_v1.2_stage1",
    "stage2": "items_v2/bank_v1.2_stage2",
    "sea_air": "items_v2/bank_v1.2_sea_air",
    "costs": "items_v2/bank_v1.2_costs",
    "likes": "items_v2/likes_v1.2",
    "subjects": "items_v2/subjects_v1.2",
    "fixed_texts": "items_v2/fixed_texts_v1.2",
    "group_costs": "items_v2/group_costs_v1.1",
    "starter_steps": "items_v2/starter_steps_v1.0",
    "dirs": "grouping/directions_v0.7",
    "groups": "grouping/dept_groups_v0.7",
    "classes": "grouping/dept_classes_v0.7",
    "units": "grouping/units_grouped_v0.7",
    "group_intro": "grouping/group_intro_v0.7",
    "trait_table": "items/group_trait_v0.3",
    "salary": "salary/group_salary_summary_v0.4",
    "result_texts": "items/result_texts_v0.3",
    "schools": "raw/udb_114/school_list_114",
}.items()}
PATHS["stage3_dir"] = os.path.join(ROOT, "data", "items_v3")   # 第三層題庫資料夾（讀 STAGE3_GLOB）
STAGE3_GLOB = "bank_v1.3_stage3_*.csv"

PARAMS = {
    "ENTER_MIN": 80,                 # 最高方向強度 ≥ 此值，才有方向進第二階段
    "LEAD_GAP": 15,                  # 規則 A：最高者領先第二名 ≥ 此值 → 只有它進（只影響情況分類，不影響進入名單，見文件）
    "CLOSE_GAP": 5,                 # 規則 B：與最高者差 ≤ 此值的方向一起進（v1.6 拿掉「一起進的也要 ≥80」）
    "ALL_CLOSE_UNDIFF": True,        # 暫定：14 個方向全部都在「一起進」範圍內 → 看不出突出方向（給 14 張卡），不是 14 個全進
    "ALSO_MIN": 62.5,                # 也可以看看：強度 ≥ 此值（＝4 題平均 3.5）
    "ALSO_GAP": 20,                  #             且與最高者差 ≤ 此值
    "ALSO_MAX": 3,
    "FACULTY_NOTE_MIN_STAFF": 5,
    "GROUP_SIDE_HIGH": 4.0,          # 共識值 ≥ → 科系群偏高端（＝兩位評分員都在高端）
    "GROUP_SIDE_LOW": 2.0,           # 共識值 ≤ → 科系群偏低端
    "TRAIT_LABEL_MIN_NEAR": 2,       # 相近 ≥ 此數且落差 0 → 顯示「也相近」標記
    "TRAIT_MAX_MARK_SENTENCES": 1,   # 每群最多幾句相近說明
    "TRAIT_MAX_GAP_SENTENCES": 1,    # 每群最多幾句落差提醒
    "TIER_MID_MIN": 60,              # 最高方向 ≥ 此值且 < ENTER_MIN → 中；< 此值 → 低（不先四捨五入）
    "MID_REL_GAP": 30,               # 中：最高 −（70 張興趣卡個人平均換 0–100）≥ 此值 → 列出並標「目前傾向還不明顯」
    "MID_FLAT_MODE": "list",         # 中但沒有高出 MID_REL_GAP（暫定）："list"＝照樣列出；"cards"＝只給方向卡
    "LIST_CLOSE_GAP": 5,            # 中、低：與最高差 ≤ 此值的方向一起列出
    "LIST_MAX": 3,                   # 最多列幾個方向（v1.6：切在同分中間 → 同分的都列，但最多 LIST_TIE_MAX）
    "LIST_TIE_MAX": 4,               # v1.6：同分帶進來後的總數上限；會超過就同分的全部不帶
    "LOW_TEXT_VARIANT": "B",         # 低級文字：v0.6 預設 B（老闆 2026-11-30 確認）；A＝老闆原句（含「適合」），保留為參數
    "ENUM_CAP": 20000,               # 算術／統計確定的窮舉上限；超過就當作「還不確定」（保守：繼續問）
    "EARLY_ARITH": True,
    "TRAIT_EXTRA_FACETS": [],
}
TIER_ZH = {"high": "高", "mid": "中", "low": "低", "none": "看不出方向"}
KNOWN_EXCEPTION_KEYS = ["tier_low_title_A"]   # 含「適合」：老闆原句，禁用字檢查的已知例外
LIKES_NEUTRAL_NOTE = ("很多事你目前覺得沒什麼感覺，這在高中階段很常見。"
                      "可以從下面的方向挑一兩個，找機會實際接觸看看，感覺可能會改變。")
EPS = 1e-9
UNCLEAR = "?"
MATCH_FACETS = ["HND", "SOC", "STR", "ENV", "HLP"]   # 也是說明句的同分先後順序
ONE_SIDED = {"HLP"}                                  # 只看學生「重視」那一端

REGION_OF_COUNTY = {
    "臺北市": "北部", "新北市": "北部", "基隆市": "北部", "桃園市": "北部",
    "新竹市": "北部", "新竹縣": "北部", "宜蘭縣": "北部",
    "苗栗縣": "中部", "臺中市": "中部", "彰化縣": "中部", "南投縣": "中部", "雲林縣": "中部",
    "嘉義市": "南部", "嘉義縣": "南部", "臺南市": "南部", "高雄市": "南部", "屏東縣": "南部",
    "花蓮縣": "東部", "臺東縣": "東部",
    "澎湖縣": "離島", "金門縣": "離島", "連江縣": "離島",
}
REGION_ORDER = ["北部", "中部", "南部", "東部", "離島"]

FIXED_TEXT = {
    "result_heading": "目前興趣方向相近、可以優先了解的科系",
    "how_to_read": (
        "這份結果是依你這次的作答整理出來的。除了列出的方向，你也可以了解其他方向。"
        "興趣會隨經驗改變，建議實際去看看課程內容、和學長姐或老師聊聊，再做決定。"
    ),
    "data_source": (
        "科系資料：教育部 114 學年度大專校院一覽表中，學測可報考的大學與科大學士班（126 校、2,444 個系）。"
        "縣市：教育部 114 學年度全國大專校院名錄的學校本部地址（分部或其他校區可能不同）。"
        "加註：依各系所屬學院與公開的專任教師資料整理，只是提醒「這個系和同類科系不太一樣」，不改變歸類。"
    ),
    "limitations": (
        "這是一份興趣探索，不是能力測驗，也不能預測你讀得好不好；高中科目的「把握」是你自己填的感覺，不是成績。"
        "方向是看每個方向的 5 張興趣卡，加上你對高中科目的作答；細到科系群時，每群多半只根據 1 到 2 題，題數少，可能因為一兩題的作答而不同。"
        "所以分數只是這次作答的整理：列出的方向依分數由高到低排，但差幾分不代表真的有差別。"
        "同一類的科系，各校課程仍有差異，請以各校公告為準。題目與門檻還沒經過正式預試。"
    ),
    "trait_note": (
        "「做事風格和在乎的事」每一項只有 1 題，只當補充說明，不會增加或拿掉任何科系群。"
        "科系群那一邊的描述，是兩位評分者對這群科系一般學習情形的判斷，各校差異可能很大。"
    ),
    "privacy": "這份測驗不用登入，也不會問你的名字或聯絡方式。為了把題目改得更好，你做完時，作答內容會用一組隨機代碼匿名存在這台電腦裡，不會記下你的網路位址。也會記下每一頁作答花了多少時間，用來把題目改得更好，以及在答得很快時提醒你結果先當參考。如果不想被存，在看到結果之前關掉頁面就可以。",
    "one_item_note": "這個科系群只根據 1 題，建議實際去看看課程內容。",
}
SCREEN_TEXT = {
    "directions": "綜合你這次對各種事和高中科目的作答，下面這幾個方向和你目前比較相近，可以優先了解。",
    "self_selected": "下面是你自己挑選、想細看的方向。",
    "undifferentiated_flat": (
        "你對很多方向的興趣差不多，目前還看不出特別突出的方向。下面 14 張卡片介紹不同的方向，"
        "你可以挑 1–2 個最想了解的，再回答幾題細看。"
    ),
    "undifferentiated_broad": (
        "你對很多方向都有興趣，目前還看不出哪幾個特別突出。下面 14 張卡片介紹不同的方向，"
        "你可以挑 1–2 個最想了解的，再回答幾題細看。"
    ),
    "all_low": (
        "這次的題目裡，你對大部分活動目前都不太有感覺。這很常見，可能只是還沒機會接觸。"
        "下面 14 張卡片介紹不同的方向，你可以挑 1–2 個看起來有一點好奇的，再回答幾題細看；"
        "也可以先多接觸不同活動，之後再做一次。"
    ),
    "too_many_unclear": (
        "有不少題目你選了「看不懂這題」，所以這次的結果可能不完整，我們先不整理方向。"
        "可以找輔導室老師一起看看題目，再重新作答；也可以先瀏覽下面 14 張方向卡片。"
    ),
}
MULTI_DIR_NOTE = "你的興趣跨了好幾個方向，這很常見；每個方向都整理在下面，可以一起比較看看。"
BANNER_TEXT = {"incomplete": "還有題目沒有回答，這份結果是依已回答的題目整理的。"}
INCOME_OUTLOOK_NOTE = (
    "你在作答中把以後的收入或畢業後的方向看得比較重。各學門畢業生的就業情形，"
    "可以到勞動部公開的大專畢業生就業相關統計查看，再對照你在意的地方。"
)

# 學生特質摘要句（中性、不貼標籤）。None＝不寫句子。
SUMMARY_TEXT = {
    "PAY": {"high": "比起每天做的事是不是很喜歡，你在作答中把以後的收入看得比較重。",
            "low": "你更在意每天做的事是不是自己喜歡的，收入放在比較後面。", "mid": None},
    "OUT": {"high": "你希望畢業後要做什麼比較清楚、工作機會比較多。",
            "low": "比起一開始就把方向定下來，你更想保留試試很多可能的空間。", "mid": None},
    "HLP": {"high": "你很在意每天做的事能直接幫到某個人。",
            "low": "比起直接幫到某個人，你目前比較在意事情本身做得好不好。", "mid": None},
    "SOC": {"high": "做事時，你比較喜歡和幾個人邊討論邊一起做，也願意和不同的人打交道。",
            "low": "做事時，你比較喜歡一個人安靜專心，面對東西、資料或作品。",
            "mid": "一個人專心做和跟別人一起做，兩種方式你都可以。"},
    "HND": {"high": "你比較喜歡用雙手做出或修好東西，邊做邊懂。",
            "low": "你比較喜歡在紙上或腦中把問題想通，先弄懂道理再動手。",
            "mid": "動手做和動腦想，兩種方式你都可以。"},
    "STR": {"high": "你比較喜歡每天狀況都有新變化、答案不只一種的事。",
            "low": "你比較喜歡有清楚步驟、做對就知道的事。",
            "mid": "步驟清楚和變化多，兩種方式你都可以。"},
    "ENV": {"high": "你比較喜歡常到戶外或不同地點走動。",
            "low": "你比較喜歡在固定的座位或室內空間做事。",
            "mid": "室內固定和到處走動，兩種方式你都可以。"},
}
# 學生端短句（說明句前半）
STU_PHRASE = {
    ("SOC", "high"): "你比較喜歡和人一起做事", ("SOC", "low"): "你比較喜歡一個人專心做事",
    ("HND", "high"): "你比較喜歡動手做", ("HND", "low"): "你比較喜歡動腦把問題想通",
    ("STR", "high"): "你比較喜歡每天有新變化", ("STR", "low"): "你比較喜歡有清楚的步驟",
    ("ENV", "high"): "你比較喜歡到戶外或不同地點走動", ("ENV", "low"): "你比較喜歡在室內固定的地方做事",
    ("HLP", "high"): "你很在意每天做的事能直接幫到人",
}
# 科系群端短句（依群偏向的那一端）
GRP_PHRASE = {
    ("SOC", "high"): "和人面對面討論、合作、溝通", ("SOC", "low"): "自己面對資料、作品或器材",
    ("HND", "high"): "實作、操作器材", ("HND", "low"): "閱讀、推理、計算",
    ("STR", "high"): "要依現場狀況自己判斷", ("STR", "low"): "照明確的步驟和規範做事",
    ("ENV", "high"): "到戶外或不同現場", ("ENV", "low"): "在室內固定地點",
    ("HLP", "high"): "直接服務、照顧或教導某個人", ("HLP", "low"): "直接服務某個人",
}


def _mark_sentence(f, side):
    return "%s；這群科系的學習中，%s的時候也比較多。" % (STU_PHRASE[(f, side)], GRP_PHRASE[(f, side)])


def _gap_sentence(f, stu_side, grp_side):
    if f in ONE_SIDED:
        return "%s；這群科系%s的時候比較少，可以先去了解畢業生實際在做什麼。" % (
            STU_PHRASE[(f, stu_side)], GRP_PHRASE[(f, "low")])
    return "%s；這群科系%s的時候不少，可以先去了解實際上課和實習的樣子。" % (
        STU_PHRASE[(f, stu_side)], GRP_PHRASE[(f, grp_side)])


TRAIT_LABEL = "跟你的做事風格或在乎的事也相近"
def unit_visible(r):
    """v0.7：units 的「對外顯示」欄。只有明確寫「否」才不顯示；沒有這一欄（舊版 units）或空白一律當「是」。"""
    return (r.get("對外顯示") or "").strip() != "否"


def load_trait_table(path=None):
    """讀科系群特質共識表。回傳 (table, info)。table[group][facet] = 共識值（只收「可用」的格子）。
    檔案不存在、格式不對、某格不可用 → 該格不收；任何情況都不丟例外。"""
    path = path or PATHS["trait_table"]
    info = {"path": os.path.relpath(path, ROOT) if path.startswith(ROOT) else path,
            "available": False, "error": "", "usable_cells": 0}
    table = {}
    if not os.path.exists(path):
        info["error"] = "檔案不存在"
        return table, info
    try:
        rows = _read_csv(path)
        for r in rows:
            g = (r.get("group_code") or "").strip()
            if not g:
                continue
            for f in MATCH_FACETS:
                if (r.get(f + "_status") or "").strip() != "usable":
                    continue
                try:
                    v = float((r.get(f) or "").strip())
                except ValueError:
                    continue
                if 1.0 - EPS <= v <= 5.0 + EPS:
                    table.setdefault(g, {})[f] = v
                    info["usable_cells"] += 1
        info["available"] = info["usable_cells"] > 0
    except Exception as ex:  # noqa: BLE001  讀檔失敗一律當作沒有評分表
        table = {}
        info["error"] = "讀取失敗：%r" % (ex,)
    return table, info

def to100(mean):
    """1–5 的平均 → 0–100（線性）。"""
    return None if mean is None else (mean - 1.0) / 4.0 * 100.0


def cap_list(ds, S, n, tie_max=None):
    """ds 已依分數由高到低排好；最多取 n 個。切在同分中間（第 n 與第 n+1 個同分）時（v1.6）：
    同分的都取，但總數最多 tie_max（預設 LIST_TIE_MAX）；會超過時，同分的那一批全部不取（不抽籤）。"""
    tie_max = PARAMS["LIST_TIE_MAX"] if tie_max is None else tie_max
    if len(ds) <= n:
        return list(ds)
    cut = S[ds[n - 1]]
    tied = [d for d in ds[n:] if abs(S[d] - cut) <= EPS]
    if not tied:
        return list(ds[:n])
    if n + len(tied) <= tie_max:
        return list(ds[:n]) + tied
    return [d for d in ds[:n] if S[d] > cut + EPS]


def _tiebreak(seed):
    codes = list(bank().dir_codes)
    random.Random(seed).shuffle(codes)
    return {d: i for i, d in enumerate(codes)}

def stage2_rule(S, eligible, tb=None, params=None):
    """進第二階段的規則（純函式，可單獨測試）。
    S＝{方向: 0–100 強度}（所有有分數的方向）；eligible＝有資格進的方向（興趣證據達權重與平均門檻）。
    回傳 {"enter", "also", "case", "flags", "top", "gap2", "close_below_min", "n_close"}。

    老闆規則：
      最高者 top ≥ ENTER_MIN；與 top 差 ≤ CLOSE_GAP 的方向一起進（規則 B）；
      top 領先第二名 ≥ LEAD_GAP → 只有 top 進（規則 A）。
    暫行規則（暫定，待老闆確認）：
      (i)   top ≥ ENTER_MIN、第二名落後介於 CLOSE_GAP 與 LEAD_GAP 之間 → 只有 top 進；第二名放「也可以看看」。
      (ii)  top < ENTER_MIN → 沒有方向自動進（給 14 張方向卡讓學生自選）；接近的方向放「也可以看看」。
      (iii) v1.6 拿掉（原為「在 CLOSE_GAP 內、但本身 <80 的方向不進」）；現在只看差距與興趣門檻。
      (iv)  同分：同分一律同等對待（都進或都不進），不抽籤；排序只影響「也可以看看」超過上限時的取捨。
      另：14 個方向全部落在一起進的範圍（ALL_CLOSE_UNDIFF）→ 視為看不出突出方向，給 14 張方向卡。
    比較都含等號（≥80、差 ≥15、差 ≤5），並以 EPS 容許浮點誤差。"""
    P = params or PARAMS
    tb = tb or {}
    out = {"enter": [], "also": [], "case": None, "flags": [], "top": None, "gap2": None,
           "close_below_min": [], "n_close": 0}
    if not S:
        out["case"] = "no_scores"
        return out
    order = sorted(S, key=lambda d: (-S[d], tb.get(d, 0), d))
    cand = [d for d in order if d in eligible]
    top_all = S[order[0]]
    out["top"] = top_all
    out["gap2"] = (top_all - S[order[1]]) if len(order) >= 2 else None
    n_top = sum(1 for d in order if abs(S[d] - top_all) <= EPS)
    if n_top >= 2:
        out["flags"].append("iv_tie_top")
    enter = []
    if not cand or S[cand[0]] < P["ENTER_MIN"] - EPS:
        out["case"] = "ii_below_min"
        out["flags"].append("ii")
        top = top_all
    else:
        top = S[cand[0]]
        close = [d for d in cand if top - S[d] <= P["CLOSE_GAP"] + EPS]
        out["n_close"] = len(close)
        # v1.6：拿掉暫行規則 (iii)，差距內有資格的方向都一起進；close_below_min 保留為空清單。
        enter = list(close)
        g2 = out["gap2"]
        if n_top >= 2:
            out["case"] = "iv_tie"
        elif g2 is None or g2 >= P["LEAD_GAP"] - EPS:
            out["case"] = "A_single"
        elif g2 <= P["CLOSE_GAP"] + EPS:
            out["case"] = "B_multi"
        else:
            out["case"] = "i_between"
            out["flags"].append("i")
        if P["ALL_CLOSE_UNDIFF"] and len(enter) == 14:
            out["flags"].append("all_close")
            out["case"] = "all_close_undiff"
            enter = []
    out["enter"] = enter
    pool = [d for d in order if d not in enter and S[d] >= P["ALSO_MIN"] - EPS
            and top - S[d] <= P["ALSO_GAP"] + EPS]
    if out["case"] == "all_close_undiff":
        pool = []
    out["also"] = sorted(pool[:P["ALSO_MAX"]])
    return out


def tier_rule(S, eligible, M, tb=None, params=None):
    """v0.5 三級規則（純函式，可單獨測試）。S、eligible 同 stage2_rule；M＝70 張興趣卡個人平均（1–5）。
    在 stage2_rule 的輸出上加 "tier"（high／mid／low／none）、"tier_case"、"rel_top"（只在內部）。
      高：有資格的最高方向 ≥ENTER_MIN → 完全照 stage2_rule（v0.4 規則，含暫行規則 i–iv、全部接近→方向卡）。
      中：TIER_MID_MIN ≤ 最高 < ENTER_MIN。rel＝最高 − to100(M)。
          rel ≥ MID_REL_GAP → mid_rel：列出最高與差 ≤LIST_CLOSE_GAP 的有資格方向（最多 LIST_MAX）。
          rel < MID_REL_GAP → mid_flat（暫定）：MID_FLAT_MODE="list" 同上列出；"cards" → 不列出（給方向卡）。
      低：最高 < TIER_MID_MIN → 同樣列出（最多 LIST_MAX），文字用老闆指定的低級訊息。
      中、低共同：上限切在同分中間 → 同分的都列（v1.6）；列不出任何方向，或所有有分數的方向都在 LIST_CLOSE_GAP 內
                  → 沿用既有「看不出方向」（tier=none，給方向卡）。
      沒有任何有資格方向（例如全部無效或只有中間答案）→ tier=none，沿用既有規則。
    比較都含等號、不先四捨五入（79.99 屬中、59.99 屬低）。"""
    P = params or PARAMS
    tb = tb or {}
    r = stage2_rule(S, eligible, tb, P)
    r["tier"], r["tier_case"], r["rel_top"] = "none", None, None
    if r["case"] == "no_scores":
        r["tier_case"] = "no_scores"
        return r
    if r["case"] != "ii_below_min":
        if r["case"] == "all_close_undiff" or not r["enter"]:
            r["tier_case"] = "all_close_undiff"
            return r
        r["tier"], r["tier_case"] = "high", "high"
        return r
    cand = sorted([d for d in S if d in eligible], key=lambda d: (-S[d], tb.get(d, 0), d))
    if not cand:
        r["tier_case"] = "no_eligible"
        return r
    top = S[cand[0]]
    rel = (top - to100(M)) if M is not None else None
    r["rel_top"] = rel
    if top >= P["TIER_MID_MIN"] - EPS:
        tier = "mid"
        sub = "mid_rel" if (rel is not None and rel >= P["MID_REL_GAP"] - EPS) else "mid_flat"
    else:
        tier, sub = "low", "low"
    r["tier_case"] = sub
    if sub == "mid_flat" and P["MID_FLAT_MODE"] == "cards":
        r["tier_case"] = "mid_flat_cards"
        return r
    if all(top - S[d] <= P["LIST_CLOSE_GAP"] + EPS for d in S) and len(S) >= 2:
        r["tier_case"] = "all_close_undiff"
        r["also"] = []
        return r
    close = [d for d in cand if top - S[d] <= P["LIST_CLOSE_GAP"] + EPS]
    enter = cap_list(close, S, P["LIST_MAX"])
    if not enter:
        r["tier_case"] = "tie_over_max"
        return r
    r["tier"], r["enter"], r["case"] = tier, enter, sub
    order = sorted(S, key=lambda d: (-S[d], tb.get(d, 0), d))
    pool = [d for d in order if d not in enter and S[d] >= P["ALSO_MIN"] - EPS and top - S[d] <= P["ALSO_GAP"] + EPS]
    r["also"] = sorted(pool[:P["ALSO_MAX"]])
    return r

def _group_side(v):
    if v is None:
        return None
    if v >= PARAMS["GROUP_SIDE_HIGH"] - EPS:
        return "high"
    if v <= PARAMS["GROUP_SIDE_LOW"] + EPS:
        return "low"
    return None


def group_trait_match(g, ts):
    """回傳 (near[(facet, side, strength)], gap[(facet, stu_side, grp_side, strength)])。"""
    b = bank()
    row = b.trait_table.get(g, {})
    near, gap = [], []
    for f in MATCH_FACETS:
        st = ts.get(f)
        if not st or st["lean"] not in ("high", "low") or f not in row:
            continue
        if TRAIT_MATCH_EXTREME_ONLY and st["t"] not in (1, 5):
            continue
        gside = _group_side(row[f])
        if gside is None:
            continue
        strength = abs(st["t"] - 3.0)
        if f in ONE_SIDED:
            if st["lean"] != "high":
                continue
            if gside == "high":
                near.append((f, "high", strength))
            else:
                gap.append((f, "high", "low", strength))
        else:
            if gside == st["lean"]:
                near.append((f, gside, strength))
            else:
                gap.append((f, st["lean"], gside, strength))
    order = {f: i for i, f in enumerate(MATCH_FACETS)}
    near.sort(key=lambda x: (-x[2], order[x[0]]))
    gap.sort(key=lambda x: (-x[3], order[x[0]]))
    return near, gap


def group_trait_output(g, ts):
    b = bank()
    near, gap = group_trait_match(g, ts)
    label = TRAIT_LABEL if (len(near) >= PARAMS["TRAIT_LABEL_MIN_NEAR"] and not gap) else ""
    marks = [{"facet": f, "facet_name": b.facet_name[f], "text": _mark_sentence(f, side)}
             for f, side, _ in near[:PARAMS["TRAIT_MAX_MARK_SENTENCES"]]]
    gaps = [{"facet": f, "facet_name": b.facet_name[f], "text": _gap_sentence(f, ss, gs)}
            for f, ss, gs, _ in gap[:PARAMS["TRAIT_MAX_GAP_SENTENCES"]]]
    dbg = {"near": [x[0] for x in near], "gap": [x[0] for x in gap],
           "cells": {f: b.trait_table.get(g, {}).get(f) for f in MATCH_FACETS}}
    return label, marks, gaps, dbg

def _unit_entry(r):
    b = bank()
    county = b.county.get(r["學校代碼"], "")
    try:
        staff = int(r["專任人數_官方"] or 0)
    except ValueError:
        staff = 0
    show_faculty = staff >= PARAMS["FACULTY_NOTE_MIN_STAFF"] and not r["basis"].startswith("僅依系名")
    nc = r["note_college"] or ""
    if not show_faculty and "教師" in nc:
        nc = ""
    si = b.school_info.get(r["學校代碼"], {})
    out = {"school_code": r["學校代碼"], "school_name": r["學校名稱"], "dept_name": r["系所名稱"],
           "college": r["學院名稱"], "public_private": si.get("public_private", ""),
           "school_system": si.get("system", ""), "county": county,
           "region": REGION_OF_COUNTY.get(county, ""), "note_college": nc,
           "note_faculty": (r["note_faculty"] or "") if show_faculty else ""}
    # v0.7：各校偏向加註（note_program）有值才帶；照檔案值輸出，不自行補
    np_ = (r.get("note_program") or "").strip()
    if np_:
        out["note_program"] = np_
    return out


def hidden_units_debug(g):
    """v0.7：某群「對外顯示＝否」的單位（只給 _debug；不列出、不計入 unit_count）。"""
    return [{"school_name": r["學校名稱"], "dept_name": r["系所名稱"], "dept_key": r.get("dept_key", ""),
             "class_code": r["科系類代碼"], "對外顯示": (r.get("對外顯示") or "").strip(),
             "不顯示原因": (r.get("不顯示原因") or "").strip(),
             "mark": "對外顯示＝否：結果頁不列出、不計入系數"}
            for r in sorted(bank().hidden_units_by_group.get(g, []), key=lambda r: (r["學校代碼"], r["系所名稱"]))]


def group_block(g, based_on_one_item=False):
    b = bank()
    gr = b.groups[g]
    units = sorted(b.units_by_group.get(g, []), key=lambda r: (r["學校代碼"], r["系所名稱"]))   # 已排除對外顯示＝否
    by_class = {}
    for r in units:
        by_class.setdefault(r["科系類代碼"], []).append(_unit_entry(r))
    cname = {r["科系類代碼"]: r["科系類"] for r in units}
    classes = [{"class_code": k,
                "class_name": b.classes[k]["科系類名稱"] if k in b.classes else cname[k],
                "units": by_class[k]} for k in sorted(by_class)]
    return {"group_code": g, "group_name": gr["科系群"], "group_description": gr["白話說明"],
            "based_on_one_item": bool(based_on_one_item), "unit_count": len(units), "classes": classes}


def _dir_card(d):
    r = bank().directions[d]
    return {"direction_code": d, "direction_name": r["名稱"], "direction_description": r["白話說明"]}


SALARY_PATH = PATHS["salary"]
SALARY_SOURCE_NOTE = ("薪資資料：104 人力銀行職務薪資資料（2026-12-02 取得，內部原型使用）；"
                      "部分冷門職務另查官方或徵才公告，來源列在各職務下。")
SALARY_DISCLAIMER = "這是目前的行情，不是保證。"
SALARY_JOB_NOTES = {"公家機關相關人員": "這裡是人力銀行上的公家機關職缺，公務員薪資依政府俸表，不在本資料內。"}
SALARY_MAX_JOBS = 6
# 摘要檔欄名 → 輸出欄名（數字欄轉整數；空白一律 null）
SALARY_RANGE_COLS = {"starting": ("起薪_低", "起薪_中", "起薪_高", "起薪年資段"),
                     "future": ("未來_低", "未來_中", "未來_高", "未來年資段")}
SALARY_SUPP_COLS = (("monthly_low", "補充_月薪_低", "int"), ("monthly_high", "補充_月薪_高", "int"),
                    ("figure_type", "補充_數字性質", "str"), ("source_type", "補充_來源性質", "str"),
                    ("data_date", "補充_資料時間", "str"), ("source_url", "補充_來源網址", "str"))
SALARY_FLAG_SEP = "；"
# v1.2：公家機關俸表另放 civil_pay（每群一次）；job_note 改固定短句
SALARY_CIVIL_JOBS = ("公家機關相關人員",)
SALARY_CIVIL_FLAG = "公務員俸表"                 # 補充標記含此字 → 公務員補充列（移到 civil_pay）
SALARY_OLD_FLAG = "舊版"                         # 補充標記含此字 → 不該出現在摘要，出現就報錯
SALARY_CIVIL_EXAMS = ("普考及格", "高考三級及格")   # 分類標籤（只用來排序與標示，不產生數字）
SALARY_CIVIL_ITEMS = ("合計", "本俸", "專業加給")    # 數字性質以這幾個字開頭
SALARY_CIVIL_NOTE = "這裡的數字是人力銀行上的公家機關職缺；公務員的俸表數字見本群下方。"
SALARY_CIVIL_NOTE_NO_DATA = SALARY_JOB_NOTES["公家機關相關人員"]          # 沒有公務員補充列時沿用 v1.0 固定句
_SALARY = None


def _sal_int(v):
    """照檔案原文：整數字串 → int；空白 → None；其他（小數、文字）一律報錯，不自行轉換。"""
    v = (v or "").strip()
    if not v:
        return None
    if not v.isdigit():
        raise ValueError("薪資摘要出現非整數的數字欄：%r" % v)
    return int(v)


def _sal_str(v):
    v = (v or "").strip()
    return v if v else None


def _split_flags(v):
    return [f.strip() for f in (v or "").split(SALARY_FLAG_SEP) if f.strip()]


def is_civil_supplement(s):
    """公務員俸表的補充列：補充標記含「公務員俸表」（摘要 v0.3 由資料工程師依來源判斷貼上）。"""
    return SALARY_CIVIL_FLAG in s.get("flags", [])


def civil_item_labels(figure_type):
    """從數字性質判斷 (考試別, 分項)；判斷不出的給 None。只做分類，不產生數字。"""
    ft = figure_type or ""
    exam = next((e for e in SALARY_CIVIL_EXAMS if e in ft), None)
    item = next((t for t in SALARY_CIVIL_ITEMS if ft.startswith(t)), None)
    return exam, item


def build_civil_pay(job_title, civ):
    """把公務員補充列整理成 civil_pay（每筆原值照搬，另加 exam／item 分類標籤；不計算）。"""
    items = []
    for k, s in enumerate(civ):
        exam, item = civil_item_labels(s.get("figure_type"))
        it = {"exam": exam, "item": item}
        it.update(copy.deepcopy(s))
        items.append((k, it))
    exam_order = []
    for _k, it in items:
        if it["exam"] not in exam_order:
            exam_order.append(it["exam"])

    def key(t):
        k, it = t
        return (exam_order.index(it["exam"]),
                SALARY_CIVIL_ITEMS.index(it["item"]) if it["item"] in SALARY_CIVIL_ITEMS else len(SALARY_CIVIL_ITEMS), k)
    return {"job_title": job_title, "items": [it for _k, it in sorted(items, key=key)]}


def salary_table(path=None):
    """讀薪資摘要（一列＝一群的一個代表職務；同職務多列＝多筆補充資料）。
    回傳 {科系群代碼: {"jobs": [job, ...], "civil_pay": {...} 或 None}}，job 依對應序排列（同序依檔案順序）。
    只做搬移、分類與型別轉換，不做任何計算。"""
    global _SALARY
    if _SALARY is not None and path is None:
        return _SALARY
    rows = _read_csv(path or SALARY_PATH)
    by_group = {}
    for k, r in enumerate(rows):
        by_group.setdefault(r["科系群代碼"], []).append((int(r["對應序"]), k, r))
    out = {}
    for g, lst in by_group.items():
        lst.sort(key=lambda t: (t[0], t[1]))
        jobs, index = [], {}
        for _seq, _k, r in lst:
            name = r["職務"].strip()
            main = {"starting": {"low": _sal_int(r["起薪_低"]), "mid": _sal_int(r["起薪_中"]),
                                 "high": _sal_int(r["起薪_高"]), "years": _sal_str(r["起薪年資段"])},
                    "future": {"low": _sal_int(r["未來_低"]), "mid": _sal_int(r["未來_中"]),
                               "high": _sal_int(r["未來_高"]), "years": _sal_str(r["未來年資段"])},
                    "flags": _split_flags(r["顯示標記"])}
            if name not in index:
                job = {"job_title": name}
                if name in SALARY_CIVIL_JOBS:
                    job["job_note"] = None          # 先佔位置，讀完全部補充列再決定
                job.update(copy.deepcopy(main))
                job["supplements"] = []
                index[name] = job
                jobs.append(job)
            else:
                job = index[name]
                same = all(job[k2] == main[k2] for k2 in ("starting", "future"))
                if not same:
                    raise ValueError("薪資摘要：%s %s 多列的主檔欄位不一致" % (g, name))
                job["flags"] += [f for f in main["flags"] if f not in job["flags"]]
            supp = {}
            for key, col, kind in SALARY_SUPP_COLS:
                supp[key] = _sal_int(r[col]) if kind == "int" else _sal_str(r[col])
            if any(v is not None for v in supp.values()):
                supp["flags"] = _split_flags(r.get("補充_標記"))       # v1.2：每筆補充自己的標記
                if any(SALARY_OLD_FLAG in f for f in supp["flags"]):
                    raise ValueError("薪資摘要：%s %s 出現舊版補充列（不該進摘要）" % (g, name))
                job["supplements"].append(supp)
        civil_pay = None
        for job in jobs:
            civ = [s for s in job["supplements"] if is_civil_supplement(s)]
            if civ:
                if civil_pay is not None:
                    raise ValueError("薪資摘要：%s 有兩個職務帶公務員補充列" % g)
                job["supplements"] = [s for s in job["supplements"] if not is_civil_supplement(s)]
                civil_pay = build_civil_pay(job["job_title"], civ)
            if job["job_title"] in SALARY_CIVIL_JOBS:
                job["job_note"] = SALARY_CIVIL_NOTE if civ else SALARY_CIVIL_NOTE_NO_DATA
        if len(jobs) > SALARY_MAX_JOBS:
            raise ValueError("薪資摘要：%s 代表職務超過 %d 個" % (g, SALARY_MAX_JOBS))
        out[g] = {"jobs": jobs, "civil_pay": civil_pay}
    if path is None:
        _SALARY = out
    return out


def group_salary(g):
    """某科系群的 salary 欄位（每次回傳新的複本）。摘要檔沒有這一群 → 報錯（76 群都應該有）。"""
    tab = salary_table()
    if g not in tab:
        raise KeyError("薪資摘要沒有科系群 %s" % g)
    out = {"jobs": copy.deepcopy(tab[g]["jobs"])}
    if tab[g]["civil_pay"] is not None:                      # v1.2：公家機關俸表，每群一次
        out["civil_pay"] = copy.deepcopy(tab[g]["civil_pay"])
    out["source_note"], out["disclaimer"] = SALARY_SOURCE_NOTE, SALARY_DISCLAIMER
    return out


def attach_salary(res):
    """v1.0 唯一新增的輸出步驟：在列出的群（directions[].groups[]）與同方向其他群（directions[].other_groups[]）
    加 "salary"。就地修改並回傳 res。不讀、不寫任何計分欄位。"""
    for d in res.get("directions", []):
        for key in ("groups", "other_groups"):
            for g in d.get(key, []):
                g["salary"] = group_salary(g["group_code"])
    return res

def strip_debug(result):
    return {k: v for k, v in result.items() if k != "_debug"}


def brief_result(result, n_units=8):
    """v0.8：精簡版選系規則改為「有 note_program（各校加註）的系優先」：
    每群先放有 note_program 的系（依原順序，最多 n_units 個），不足 n_units 再依原順序（科系類代碼→學校代碼→系名）補滿；
    列出時仍依原順序、按科系類分組。目的是讓看樣張的人看得到各校加註。完整版不受影響。"""
    out = copy.deepcopy(strip_debug(result))
    for d in out.get("directions", []):
        for g in d.get("groups", []):
            flat = [(ci, ui) for ci, c in enumerate(g["classes"]) for ui, _u in enumerate(c["units"])]
            if n_units is None:   # v1.6：不裁切（測試版列出全部的系），欄位照算
                for c in g["classes"]:
                    c["class_unit_count"] = len(c["units"])
                g.update(units_shown=len(flat), units_omitted=g["unit_count"] - len(flat),
                         units_note_program_total=sum(bool(g["classes"][ci]["units"][ui].get("note_program"))
                                                      for ci, ui in flat))
                continue
            prog = [k for k in flat if g["classes"][k[0]]["units"][k[1]].get("note_program")]
            # v1.6：先挑「可以先看」分支裡的系（同樣有加註的優先），再照原規則補滿。
            first = {x["branch_code"] for x in g.get("branches", []) if x["status"] == "preferred"}
            pref = [k for k in prog + flat if g["classes"][k[0]].get("branch_code") in first]
            pick = list(dict.fromkeys(pref))[:n_units]
            pick += [k for k in prog if k not in pick][:n_units - len(pick)]
            pick += [k for k in flat if k not in pick][:n_units - len(pick)]
            pick = set(pick)
            new_classes = []
            for ci, c in enumerate(g["classes"]):
                keep = [u for ui, u in enumerate(c["units"]) if (ci, ui) in pick]
                if keep:
                    new_classes.append({**c, "units": keep, "class_unit_count": len(c["units"])})
            shown = sum(len(c["units"]) for c in new_classes)
            g["classes"] = new_classes
            g["units_shown"] = shown
            g["units_omitted"] = g["unit_count"] - shown
            g["units_note_program_total"] = len(prog)
    if n_units is None:
        out["brief_note"] = "完整列出：每個科系群的系全部列出，unit_count 為該群總系數。"
    else:
        out["brief_note"] = ("設計稿用精簡版：每個科系群只列 %d 個系（有各校加註 note_program 的系優先，其餘依原順序補滿），"
                             "unit_count 為該群總系數。" % n_units)
    return out


def _load_catalog(self):
    self.directions = {r["代碼"]: r for r in _read_csv(PATHS["dirs"])}
    self.groups = {r["科系群代碼"]: r for r in _read_csv(PATHS["groups"])}
    self.dir_groups = {}
    for g in sorted(self.groups):
        self.dir_groups.setdefault(self.groups[g]["大方向代碼"], []).append(g)
    self.classes = {r["科系類代碼"]: r for r in _read_csv(PATHS["classes"])}
    county, school_info = {}, {}
    if os.path.exists(PATHS["schools"]):
        with open(PATHS["schools"], encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
        hdr_i = next(i for i, r in enumerate(rows) if "學校代碼" in r)
        hdr = rows[hdr_i]
        ci, ki = hdr.index("學校代碼"), hdr.index("縣市別")
        pi = hdr.index("公私立") if "公私立" in hdr else None
        si = hdr.index("體制") if "體制" in hdr else None
        for r in rows[hdr_i + 1:]:
            if len(r) > ki and r[ci]:
                county[r[ci].strip()] = r[ki].strip()
                school_info[r[ci].strip()] = {
                    "public_private": r[pi].strip() if pi is not None else "",
                    "system": r[si].strip() if si is not None else ""}
    self.county, self.school_info = county, school_info
    # v0.7：「對外顯示＝否」的單位不放進 units_by_group（不列出、不計入系數），另存 hidden_units_by_group 給 _debug
    self.units_by_group, self.hidden_units_by_group = {}, {}
    self.n_units_all = self.n_units_visible = 0
    vis_schools = set()
    for r in _read_csv(PATHS["units"]):
        self.n_units_all += 1
        if unit_visible(r):
            self.n_units_visible += 1
            vis_schools.add(r["學校代碼"])
        if r["科系群代碼"] in self.groups:
            key = "units_by_group" if unit_visible(r) else "hidden_units_by_group"
            getattr(self, key).setdefault(r["科系群代碼"], []).append(r)
    self.n_schools_visible = len(vis_schools)
    self.trait_table, self.trait_table_info = load_trait_table()

SUBJECT_INTRO = """這些是高中常見的科目。
每一科回答兩件事：
你喜不喜歡這一科？
你有沒有把握學好它？
這不是成績，不用跟別人比，
照你現在的感覺選就好。
高中還沒上到、國中學過的，
照國中上課的感覺選。
國中、高中都沒學過，
或學校沒開這一科，
就按「沒上過」。
""".rstrip()

BANK_VERSION = "v1.3"
# 第三層（分支）：往下問哪些科系群、分支怎麼算（產品長 2026-12-16 暫定）
GROUP_EXPAND_GAP = 0.5      # 往下問：和該方向最高的列出科系群差 ≤ 此值（含挑一挑調整）
GROUP_EXPAND_MAX = 3        # 每個方向最多往下問幾群；切在同分 → 同分都帶
GROUP_EXPAND_TIE_MAX = 4    # 同分帶進來後最多幾群；超過就只取到那批同分之前（最高那批本身超過 → 照代碼取前 3 群）
BRANCH_MIN_WEIGHT = 1.0     # 分支有資格：證據權重 ≥ 此值
BRANCH_MIN_RAW = 3.5        #             且平均 ≥ 此值
BRANCH_CLOSE_GAP = 0.5      # 可以先看：有資格且和同群最高的有資格分支差 ≤ 此值；不設上限
BRANCH_PASS = "不分岔"
S3_INTRO = "最後再細看一點。\n這些事跟你剛剛比較有興趣的科系群有關。\n一樣照你真的感覺選；沒試過就按「沒試過」。"
S3_HEADING = "{group}：再細看一點"
BRANCH_NOTE = {
    "preferred": "依你最後一段的作答，這一群裡可以先看：{names}。",
    "others_below": "其他分支收在下面。",
    "none_eligible": "這一群裡沒有特別突出的分支，每一支都可以看看。",
    "not_asked": "這一群這次沒有往下細問，底下的分支都列出來。",
    "incomplete": "這一群還有題目沒回答，答完才會整理出可以先看哪幾支。",
    "all_similar": "這幾支你的喜好差不多，都可以先看。",
}
CARDS_PER_DIRECTION = 5
STAGE2_MEDIAN = 5
ASK_DO_OFFSET = 0
W_INTEREST = 0.4
SCORE_TEXT = {
    "title": "14 個方向的分數（由高到低）",
    "body": (f"接近程度是把兩種作答合起來算：興趣卡佔 {10 * W_INTEREST:g} 成，"
             f"高中科目（喜不喜歡、有沒有把握）佔 {10 * (1 - W_INTEREST):g} 成。"
             f"這是依你這次作答算出來的，不是能力，也不是成績。每個方向只有 {CARDS_PER_DIRECTION} 張興趣卡，"
             f"差 {PARAMS['LIST_CLOSE_GAP']} 分以內可以當作差不多。"),
    "labels": {"strength": "接近程度", "interest": "興趣卡", "subject": "高中科目", "max": "滿分 100",
               "subject_overall": "教育方向沒有專屬科目，用你全部科目的平均",
               "subject_none": "沒有作答，這個分數只看興趣卡"},
}
SCORE_STATUS = {"listed": "優先了解", "also": "也可以看看", "interest_high": "很喜歡或常會去做", "other": ""}
W_LIKE = W_CONF = 0.5
SB_MIN_WEIGHT = 1.0
DIR_MIN_WEIGHT = 2.0
INTEREST_GUARD = 3.5
# v1.8 第一層「分數太平均」：D1＝最高 S − 14 個方向比較分數的中位數
FLAT1_GAP = 16.0     # D1 < 此值（分析師用 D1 新定義重新校準：thresholds_flat_v2.json） → 列出方向時標題用「目前傾向還不明顯」那一組（unclear_tendency）
FLAT1_STOP = 8.0     # D1 < 此值（且不是自選）→ 不自動列出方向，走「看不出突出方向」、給 14 張方向卡自選
FLAT1_TEXT = "你對各個方向的興趣目前差不多，所以這次先不往下細問。可以從下面挑 1–2 個想多了解的方向，再回答幾題細看。"
GROUPS_FLAT_NOTE = "這個方向裡，有好幾個科系群你的喜好差不多，可以都看看。"
GROUPS_FLAT_MIN = 4          # 列出的科系群 ≥ 此數 → 加 groups_flat_note
GROUPS_FLAT_ALL_MIN = 3      # 或有資格的群全部被列出而且 ≥ 此數
# v1.8 規則 B v2：作答品質（只看第一段的 70 張興趣卡與作答順序；data/diag_v4/thresholds_v2.json）
Q_MIN_CARDS = 30               # 70 張興趣卡中 1–5 整數作答 < 此數 → 不判
Q_NOINFO_SHARE = 0.90          # 出現最多的答案比例 ≥ 此值……
Q_NOINFO_DISTINCT_CARDS = 2    # ……而且沒有任何方向有 ≥ 此數張卡同時高於（或低於）眾數 → 無資訊
Q_PATTERN = 0.80               # 依作答順序，間隔 2–6 題相同的比例最大值 ≥ 此值……
Q_PATTERN_MODAL_MAX = 0.70     # ……而且出現最多的答案比例 < 此值 → 可能亂答（規律亂按）
# v1.9 選項 C：Q_SIG_BOTH、Q_SIG_WITHIN、Q_REMIND_SIGNALS 依公開真人資料重新校準
# （data/diag_v5/validation_real_v5.json、data/diag_v5/selection_rule_v5.json：認真作答者被判可能亂答 9.1% → 0.79%）。
Q_SIG_BOTH = 0.16              # 訊號 1：min(選 1 的比例, 選 5 的比例) ≥ 此值（v1.8 是 0.11）
Q_SIG_CONFLICT = 2             # 訊號 2：5 張卡同時有 1 和 5 的方向數 ≥ 此值
Q_SIG_WITHIN = 1.60            # 訊號 3：方向內標準差 ≥ 此值（v1.8 是 1.25）
Q_JUNK_SIGNALS = 3             # 3 個訊號中 ≥ 此數 → 可能亂答
Q_REMIND_SIGNALS = 3           # 3 個訊號中 ≥ 此數 → 提醒（v1.8 是 2）。和 Q_JUNK_SIGNALS 相同且可能亂答先判，
                               # 所以內容訊號不再單獨產生「提醒」；提醒級保留給下面的「答太快」。
# v1.9「答太快」提醒（只提醒：不判可能亂答、不擋人、不改列出的方向）。
# 每題 2 秒是文獻慣用切點（Huang et al. 2012, DOI 10.1007/s10869-011-9231-8）；
# 公開真人資料裡每題不到 2 秒的約 1%（713／約 7.3 萬）。門檻要等真人預試再校。
Q_FAST_SEC_PER_ITEM = 2.0      # 一頁 seconds < 此值 × n_items（嚴格小於）→ 這頁算答太快
Q_FAST_PAGES = 3               # 第一段興趣卡頁中答太快的頁數 ≥ 此值，而且內容判定是 normal → 提醒
QUALITY_FAST_TEXT = "這次有幾頁答得很快，下面的結果先當參考。如果剛才是趕時間，可以找一段不趕的時間再做一次。"
QUALITY_TEXT = {
    "junk": ("這次的作答裡，有不少地方前後不太一致，例如同一類的事有的選了很喜歡、有的選了很不喜歡。"
             "下面的結果可能不太準，先當作參考就好；建議找一段不趕的時間，再做一次。"),
    "remind": "有幾題的答案前後不太一致，下面的結果先當參考。如果剛才答得比較快，可以找時間再做一次。",
    "noinfo": ("這次的答案幾乎都一樣，還看不出你對哪些方向比較有興趣。下面 14 張卡片介紹不同的方向，"
               "可以挑 1–2 個想了解的，再回答幾題細看；也可以找時間再做一次。"),
}
QUALITY_KEYS = ("n_card_int", "n_unclear", "n_not_tried", "modal_share", "distinct_dirs", "share_1", "share_5",
                "both_ends", "conflict_dirs", "within_sd", "f_ratio", "pair_diff", "pattern", "longest_run")
INTEREST_GUARD_FALLBACK = 3.0   # 備援門檻（v1.7 預設 3.0；None＝關閉）：沒有任何方向過 INTEREST_GUARD 時，才改用這個值重判一次
INTEREST_HIGH_MIN = 80
INTEREST_HIGH_MAX = 2
COMBO_HIGH_MIN = 62.5
UNCLEAR_MAX = 23
GROUP_MIN_WEIGHT = 0.5
GROUP_LIST_MIN_RAW = 3.5
GROUP_LIST_MAX = 3
GROUP_LIST_CLOSE_GAP = 0.5
T2_ADJ = 0.5
SEA_AIR = ("D11-G9", "D11-G10")
SEA_AIR_W_INTEREST = SEA_AIR_W_PREF = 0.5
CLEAR_MIN_ALL = 25
MIDDLE_RATIO_HIGH = 0.40
LIKES_MANY_NEUTRAL = 8
LIKES_MANY_LIKE = 10
TRAIT_MATCH_EXTREME_ONLY = True
SCALES = {
    "interest_do": ("一定不會", "不太會", "不一定", "應該會", "一定會"),
    "like": ("很不喜歡", "不太喜歡", "沒感覺／不清楚", "有點喜歡", "很喜歡"),
    "cost": ("很難接受", "不太能接受", "說不上來", "還能接受", "完全可以接受"),
    "confidence": ("完全沒把握", "不太有把握", "說不上來", "蠻有把握", "很有把握"),
    "style": ("很像左邊", "有點像左邊", "兩邊差不多", "有點像右邊", "很像右邊"),
    "tradeoff": ("一定選左邊", "比較偏左邊", "兩邊差不多", "比較偏右邊", "一定選右邊"),
    "rank": ("第 1", "第 2", "第 3"),
    "pick": ("最想做", "最不想做", "都差不多"),
}
SCALES.update(interest_like=SCALES["like"], subj_like=SCALES["like"], subj_conf=SCALES["confidence"])
SCALE_KEY = dict(LIKE="like", PREF="like", T6="cost", T7="confidence",
                 T5="style", T3="tradeoff", T4="rank", T2="pick")
T35_POLARITY = dict(SOC="右", HND="左", STR="右", ENV="右", PAY="左", HLP="右", BAL="左")
RANK_CODES = ("PAY", "OUT", "HLP", "AUT", "PAS", "BAL", "ACH", "SOC")
FOLLOW_OPTIONS = {"N-": "不想試", "N0": "不確定", "N+": "想試試"}
SOURCE_TYPES = ("官方資料", "學校資料", "媒體報導", "從業人員分享", "國外職業資料")
BANNED = ("適合", "推薦", "保證", "排名")
RESULT_BANNED = ("不行", "不擅長", "沒天分", "弱項", "能力不足", "天分不足", "缺點")
LOW_A_TITLE = "目前台灣無適合的科系，但相對適合的方向有："
ITEM_FIELDS = "item_id stage block direction group measures stem options scoring source_exp rationale ask".split()
BANK_KEYS = ("stage1", "stage2", "sea_air", "costs", "likes")
OPTIONAL_FILES = ("group_costs", "starter_steps", "group_intro")


@lru_cache(maxsize=16384)
def _bad_word(value, result):
    return next((w for w in ("【待", *BANNED, *(RESULT_BANNED if result else ())) if w in value), None)


def check_text(value, result=False, path=()):
    if isinstance(value, dict):
        for key, child in value.items():
            check_text(key, result)
            check_text(child, result, (*path, key))
    elif isinstance(value, (list, tuple)):
        for child in value:
            check_text(child, result, path)
    elif isinstance(value, str):
        if path[-2:] == ("salary", "disclaimer") and value == SALARY_DISCLAIMER:
            return
        if path and path[-1] in ("tier_low_title_A", "title", "screen_text") and value.startswith(LOW_A_TITLE):
            value = value[len(LOW_A_TITLE):]
        word = _bad_word(value, result)
        if word:
            raise ValueError(f"{'.'.join(path)} 含「{word}」：{value}")


def _read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        for n, row in enumerate(rows, 2):
            if None in row or None in row.values():
                raise ValueError(f"{path} 第 {n} 列欄數不符")
        return rows


def split_codes(raw):
    return [s.strip() for s in re.split("[;；]", raw) if s.strip()]


def reserved(row):
    return "備用" in row["block"] or row["item_id"].split("-")[-1].startswith("B")


def verified(row):
    return all("【待查證】" not in row[k] for k in ("stem", "scoring", "rationale"))


def parse_item(row, kind, opt_stems, warnings, texts):
    iid, opts = row["item_id"], row["options"]
    unclear = texts["BUTTON.看不懂"]
    untried = texts["BUTTON.沒試過"]
    item = dict(item_id=iid, kind=kind, stem=row["stem"], unclear=dict(value="?", label=unclear))
    if kind == "T1":
        ask = row["ask"] or ("喜歡" if row["stage"] in ("2", "S2") else "")
        if ask not in ("喜歡", "會不會"):
            raise ValueError(f"{iid} 興趣卡問法錯誤：{ask}")
        item.update(ask=ask, prompt=texts["CUE." + ask])
        scale_key = "interest_like" if ask == "喜歡" else "interest_do"
    elif kind == "SUBJ":
        ask = row["ask"]
        if ask not in ("喜歡", "把握"):
            raise ValueError(f"{iid} 學科問法錯誤：{ask}")
        item.update(subject=row["subject"], ask=ask, extra=[dict(value="U", label="沒上過")])
        scale_key = "subj_like" if ask == "喜歡" else "subj_conf"
    else:
        scale_key = SCALE_KEY[kind]
    labels = SCALES[scale_key]
    suffix = "；"
    if scale_key == "interest_like":
        prompt = texts["FOLLOW_PROMPT"]
        choices = "｜".join(FOLLOW_OPTIONS.values())
        suffix = f"｜{untried}；選「{untried}」才出現「{prompt}」：{choices}；"
        item["followup"] = dict(prompt=prompt, options=[
            dict(value=k, label=v) for k, v in FOLLOW_OPTIONS.items()])
    elif kind == "T7":
        suffix = f"｜{untried}；"
    elif kind == "SUBJ":
        suffix = "｜沒上過；"
    if scale_key == "interest_like" or kind == "T7":
        item["extra"] = [dict(value="N", label=untried)]
    if kind not in ("T4", "T2"):
        item["scale"] = [dict(value=n, label=s) for n, s in enumerate(labels, 1)]
        if kind in ("T3", "T5"):
            matches = opts.startswith("／".join(labels) + "｜") and opts.endswith("另設：" + unclear)
        else:
            matches = opts == "｜".join(labels) + suffix + "另設：" + unclear
        if not matches:
            warnings.append(f"{iid} 量尺文字或標點與常數不同")
    if kind in ("T3", "T5"):
        for key, side in (("left", "左"), ("right", "右")):
            m = re.search(side + "：([^｜；]+)", opts)
            if not m or not m[1].strip():
                raise ValueError(f"{iid} 缺少{side}句：{opts}")
            item[key] = m[1].strip()
        facet = iid.split("-")[2]
        if not re.search(T35_POLARITY[facet] + "端?＝" + facet, row["scoring"]):
            warnings.append(f"{iid} scoring 未標示規定的高端")
    if kind == "T4":
        choices = [s.strip() for s in opts.partition("｜")[0].rsplit("：", 1)[-1].split("／")]
        if len(choices) != 8 or not all(choices):
            raise ValueError(f"{iid} 排序選項錯誤：{opts}")
        item.update(choices=[dict(code=k, label=v) for k,v in zip(RANK_CODES, choices)],
                    pick=1 if reserved(row) else 3)
    if kind == "T2":
        numbers = "①②③④"
        parts = opts.partition("｜")[0].split("／")
        groups = split_codes(row["group"])
        if len(parts) != 4 or len(groups) != 4:
            raise ValueError(f"{iid} 挑一挑需要四組：{opts} / {row['group']}")
        options = []
        for n, part, group in zip(numbers, parts, groups):
            m = re.fullmatch(n + "([^／｜①②③④]+)", part.strip())
            if not m or not m[1].strip():
                raise ValueError(f"{iid} 選項格式錯誤：{opts}")
            label = m[1].strip()
            mappings = re.findall(n + r"→(D\d+-G\d+)", row["scoring"])
            if any(code != group for code in mappings):
                raise ValueError(f"{iid} group 與 scoring 不符：{row['group']} / {row['scoring']}")
            placeholders = {"【待C：航海】": SEA_AIR[0], "【待C：飛行】": SEA_AIR[1]}
            if label in placeholders:
                resolved = placeholders[label]
                if resolved != group:
                    warnings.append(f"{iid} {label} 群代碼改為 {resolved}")
                group = resolved
                if group not in opt_stems:
                    raise ValueError(f"{iid} 找不到 {group} 的 T2OPT：{opts}")
                label = opt_stems[group]
            options.append(dict(group=group, label=label))
        item.update(t2_options=options, t2_steps=list(labels[:2]), t2_same=labels[2])
    check_text(item)
    return item


class Bank:
    def __init__(self):
        missing = [PATHS[k] for k in (*BANK_KEYS, "groups") if not Path(PATHS[k]).is_file()]
        if missing:
            raise FileNotFoundError("缺少資料檔：" + "、".join(map(str, missing)))
        self.missing_files = [Path(PATHS[k]).name for k in OPTIONAL_FILES if not Path(PATHS[k]).is_file()]
        self.warnings = []
        _load_catalog(self)
        self.dir_codes = sorted(self.dir_groups)
        self.texts = {r["key"]: r["text"] for r in _read_csv(PATHS["result_texts"])}
        check_text(self.texts, True)
        self.fixed_texts = {r["key"]: r["text"].replace("\r\n", "\n").replace("\\n", "\n")
                            for r in _read_csv(PATHS["fixed_texts"])}
        self.intro = {k.removeprefix("INTRO."): v for k, v in self.fixed_texts.items()
                      if k.startswith("INTRO.")}
        check_text(self.fixed_texts)
        self.raw = {k: _read_csv(PATHS[k]) for k in BANK_KEYS}
        self.rows, self.items = {}, {}
        self.cards1, self.picks = defaultdict(list), defaultdict(list)
        self.cards, self.confidence = {}, {}
        self.traits, self.likes, self.cost_items = [], [], []
        self.sea = {g: defaultdict(list) for g in SEA_AIR}
        opt_stems = {r["group"]: r["stem"] for r in self.raw["sea_air"]
                     if r["item_id"] == f"S2-T2OPT-{r['group']}-01"}
        self.item_groups = {}
        for key, rows in self.raw.items():
            for r in rows:
                iid, d, group = r["item_id"], r["direction"], r["group"]
                if list(r) != ITEM_FIELDS or iid in self.rows or not iid or not r["stem"].strip():
                    raise ValueError(f"{key} 欄位、重複題號或空白題幹：{iid}")
                self.rows[iid] = r
                kind = r["block"].split("-")[0].replace("備用", "")
                if key == "sea_air" and kind in ("T2", "COST", "ENTRY"):
                    self.sea[group]["T2OPT" if kind == "T2" else kind].append(iid)
                    continue
                self.items[iid] = parse_item(r, kind, opt_stems, self.warnings, self.fixed_texts)
                if key == "stage1" and kind in ("T1", "T7"):
                    groups = split_codes(group)
                    if not groups or any(g not in self.dir_groups.get(d, []) for g in groups):
                        raise ValueError(f"{iid} 方向與群不符：{group}")
                    self.item_groups[iid] = groups
                if reserved(r):
                    if kind == "T5" and iid.split("-")[2] in PARAMS["TRAIT_EXTRA_FACETS"]:
                        self.traits.append(iid)
                    continue
                if key == "sea_air":
                    self.sea[group][kind].append(iid)
                    if kind == "T1" and iid.endswith("-01"):
                        self._add_card(group, iid)
                elif key == "stage2" and kind == "T1":
                    self._add_card(group, iid)
                elif key == "stage2":
                    self.picks[d].append(iid)
                elif kind == "T1":
                    self.cards1[d].append(iid)
                elif kind == "T7":
                    if d in self.confidence:
                        raise ValueError(f"{iid} 把握題重複")
                    self.confidence[d] = iid
                elif key == "stage1":
                    self.traits.append(iid)
                elif key == "likes":
                    self.likes.append(iid)
                elif key == "costs":
                    self.cost_items.append(iid)
        self._load_subjects()
        self._load_branches()
        for family in (*self.sea.values(), self.cards1, self.picks):
            for ids in family.values():
                ids.sort()
        self.card1_ids = [i for d in self.dir_codes for i in self.cards1[d]]
        self.sea_ids = {r["item_id"] for r in self.raw["sea_air"]}
        self.fixed = (self.card1_ids + self.subject_ids + self.likes + list(self.confidence.values())
                      + self.traits + self.cost_items)
        self.facet_name = dict(HND="動手做", SOC="和人一起做", HLP="直接幫到人", STR="做事方式", ENV="工作環境")
        self._check()
        self._load_notes()

    def _load_subjects(self):
        self.subject_ids = []
        self.subject_items = {}
        self.subject_weights = {}
        for row in _read_csv(PATHS["subjects"]):
            iid, subject, ask = row["item_id"], row["subject"], row["ask"]
            pair = self.subject_items.setdefault(subject, {})
            if (iid in self.rows or ask in pair or not subject or not row["stem"].strip()
                    or row["stage"] != "S1" or row["block"] != "SUBJ"):
                raise ValueError(f"{iid} 學科題重複或欄位錯誤")
            weights = {d: float(row["w_" + d]) for d in self.dir_codes}
            if (set(weights.values()) - {0, 0.5, 1}
                    or self.subject_weights.setdefault(subject, weights) != weights):
                raise ValueError(f"{iid} 學科權重錯誤或同科兩題權重不同")
            pair[ask] = iid
            self.subject_ids.append(iid)
            self.rows[iid] = row
            self.items[iid] = parse_item(row, "SUBJ", {}, self.warnings, self.fixed_texts)
        if len(self.subject_items) != 17 or any(set(p) != {"喜歡", "把握"} for p in self.subject_items.values()):
            raise ValueError("需要 17 科，每科各一題喜歡和把握")

    def _load_branches(self):
        """分支表、科系類歸屬表與第三層題庫（data/items_v3/bank_v1.3_stage3_*.csv，依檔名排序）。"""
        self.branches, self.group_branches = {}, defaultdict(list)
        for r in _read_csv(PATHS["subbranches"]):
            code, g = r["分支代碼"], r["科系群代碼"]
            if not code or code in self.branches or g not in self.groups:
                raise ValueError(f"分支代碼重複或科系群不明：{code}、{g}")
            self.branches[code] = dict(code=code, group=g, name=r["分支名稱"], description=r["白話說明"],
                                       single=r["能不能用興趣題分開"] == BRANCH_PASS)
            self.group_branches[g].append(code)
        for g in self.groups:
            codes = self.group_branches[g]
            if not codes or any(self.branches[c]["single"] for c in codes) != (len(codes) == 1):
                raise ValueError(f"{g} 分支數和「{BRANCH_PASS}」標記不符：{codes}")
        self.class_branch = {}
        for r in _read_csv(PATHS["class_branch"]):
            c, g, code = r["科系類代碼"], r["科系群代碼"], r["分支代碼"]
            if c in self.class_branch or code not in self.branches or self.branches[code]["group"] != g:
                raise ValueError(f"科系類歸屬重複或分支與群不符：{c}、{code}")
            self.class_branch[c] = code
        for g, units in self.units_by_group.items():
            for r in units:
                code = self.class_branch.get(r["科系類代碼"])
                if code is None or self.branches[code]["group"] != g:
                    raise ValueError(f"{g} 的科系類 {r['科系類代碼']} 沒有對應的分支")
        check_text([[b["name"], b["description"]] for b in self.branches.values()], True)

        self.branch_cards, self.s3_files = defaultdict(list), []
        for path in sorted(Path(PATHS["stage3_dir"]).glob(STAGE3_GLOB), key=lambda p: p.name):
            self.s3_files.append(path.name)
            for r in _read_csv(path):
                iid, code = r["item_id"], r["subbranch"]
                if list(r) != ITEM_FIELDS + ["subbranch"] or not iid or not r["stem"].strip():
                    raise ValueError(f"{path.name} 欄位錯誤或題號、題幹空白：{iid}")
                if iid in self.rows:
                    raise ValueError(f"{path.name} 題號重複：{iid}")
                if code not in self.branches:
                    raise ValueError(f"{path.name} {iid} 的分支不存在：{code}")
                if self.branches[code]["single"]:
                    raise ValueError(f"{path.name} {iid} 的分支所在科系群{BRANCH_PASS}，不用出題：{code}")
                if r["ask"] not in ("喜歡", "會不會"):
                    raise ValueError(f"{path.name} {iid} 的問法不是「喜歡」或「會不會」：{r['ask']}")
                if r["group"] != self.branches[code]["group"]:
                    raise ValueError(f"{path.name} {iid} 的科系群和分支不符：{r['group']}、{code}")
                self.rows[iid] = r
                self.items[iid] = parse_item(r, "T1", {}, self.warnings, self.fixed_texts)
                self.branch_cards[code].append(iid)
        for ids in self.branch_cards.values():
            ids.sort()
        self.s3_ids = {i for ids in self.branch_cards.values() for i in ids}

    def _add_card(self, g, iid):
        if g in self.cards or g not in self.dir_groups.get(self.rows[iid]["direction"], []):
            raise ValueError(f"{iid} 群卡重複或方向錯誤：{g}")
        self.cards[g] = iid

    def _check(self):
        if len(self.dir_codes) != 14 or len(self.groups) != 77 or set(self.cards) != set(self.groups):
            raise ValueError(f"方向或群卡數量錯誤，缺卡 {sorted(set(self.groups)-set(self.cards))}")
        for d in self.dir_codes:
            if len(self.cards1[d]) != CARDS_PER_DIRECTION or d not in self.confidence:
                raise ValueError(f"{d} 興趣卡或把握題數錯誤")
            seen = set()
            for iid in self.picks[d]:
                codes = {o["group"] for o in self.items[iid]["t2_options"]}
                if len(codes) != 4 or not codes.issubset(self.dir_groups[d]):
                    raise ValueError(f"{iid} T2 群重複或跨方向：{self.rows[iid]['group']}")
                seen.update(codes)
            if seen != set(self.dir_groups[d]):
                raise ValueError(f"{d} 挑一挑缺群")
        for g in SEA_AIR:
            if len(self.sea[g]["PREF"]) < 2 or self.sea[g]["T1"][0] != self.cards[g]:
                raise ValueError(f"{g} 缺少基本興趣或偏好題")

    def _load_notes(self):
        def optional(k):
            return _read_csv(PATHS[k]) if Path(PATHS[k]).is_file() else []
        self.intros = {r["group_code"]: r["intro_text"] for r in optional("group_intro")}
        self.steps = defaultdict(list)
        for r in sorted(optional("starter_steps"), key=lambda r: int(r["step_no"])):
            self.steps[r["direction"]].append(r["step_text"])
        self.costs = defaultdict(list)
        self.entry = {}
        self.group_costs_sea_air_duplicate = []
        for r in optional("group_costs"):
            g = r["group"]
            if r["status"] not in ("已查證", "待查證"):
                raise ValueError(f"{g} 代價狀態錯誤：{r['status']}")
            types = split_codes(r["source_type"])
            if not types or set(types)-set(SOURCE_TYPES):
                raise ValueError(f"{g} 來源性質錯誤：{types}")
            if g in SEA_AIR:
                self.group_costs_sea_air_duplicate.append(g)
            elif r["status"] == "已查證":
                self.add_cost(g, int(r["cost_no"]), r["cost_text"], types)
        for g, family in self.sea.items():
            for iid in family["COST"]:
                r = self.rows[iid]
                if verified(r):
                    types = split_codes(r["source_exp"])
                    self.add_cost(g, int(iid.split("-")[-1]), r["stem"],
                                  types if set(types).issubset(SOURCE_TYPES) else [])
            entries = [self.rows[i]["stem"].rstrip("。") for i in family["ENTRY"] if verified(self.rows[i])]
            if len(entries) > 3:
                self.warnings.append(f"{g} 入行條件只列前三條")
            self.entry[g] = dict(items=entries[:3], note=self.texts["entry_note"]) if entries else None
        for g in self.costs:
            self.costs[g] = sorted(self.costs[g], key=lambda row: row["no"])[:4]
        check_text([self.intros, self.steps, self.entry, self.costs], True)

    def add_cost(self, g, no, text, types):
        if re.search(r"\d[\d,.，]*\s*[元萬]", text):
            raise ValueError(f"{g} 代價含薪資數字：{text}")
        labels = [s for s in SOURCE_TYPES if s in types]
        self.costs[g].append(dict(no=no, text=text, source_label="、".join(labels[:2]),
                                  foreign_only=labels == ["國外職業資料"]))


_BANK = None


def bank():
    global _BANK
    if _BANK is None:
        _BANK = Bank()
    return _BANK


def configure(paths=None):
    global _BANK, _SALARY, SALARY_PATH
    for key, path in (paths or {}).items():
        if key not in PATHS:
            raise KeyError(key)
        PATHS[key] = os.fspath(path)
    SALARY_PATH = PATHS["salary"]
    _BANK = _SALARY = None


def render_item(item_id):
    return copy.deepcopy(bank().items[item_id])


def valid_answer(item_id, value):
    item = bank().items.get(item_id)
    if not item:
        return False
    if value == UNCLEAR:
        return True
    kind = item["kind"]
    if kind == "T4":
        return (isinstance(value, list) and len(value) <= item["pick"]
                and all(isinstance(k, str) and k in RANK_CODES for k in value)
                and len(set(value)) == len(value))
    if kind == "T2":
        codes = [o["group"] for o in item["t2_options"]] + ["same"]
        return (isinstance(value, dict) and set(value) == {"most", "least"}
                and all(v in codes for v in value.values())
                and (value["most"] == "same" or value["most"] != value["least"]))
    if kind == "SUBJ" and value == "U":
        return True
    if kind == "T1" and item["ask"] == "喜歡" and value in ("N", "N-", "N0", "N+"):
        return True
    if kind == "T7" and value == "N":
        return True
    return type(value) is int and 1 <= value <= 5


def _normalize(session):
    session = session or {}
    raw = session.get("answers", session)
    ans = {i: ("N0" if v == "N" and bank().items[i]["kind"] == "T1" else v)
           for i, v in raw.items() if valid_answer(i, v)
           and (not reserved(bank().rows[i]) or i in bank().traits)}
    selected = [d for d in session.get("self_selected", []) if d in bank().dir_codes]
    # v1.9：每頁作答時間（測試版伺服器的 timing 清單）原樣帶著，只給答太快提醒用；沒有就是 None。
    return dict(ans=ans, self_selected=list(dict.fromkeys(selected))[:2], seed=session.get("seed", 0),
                timing=session.get("timing") if "answers" in session else None)


def _active_state(session):
    st = _normalize(session)
    ans = st["ans"]
    # 返回修改方向後，只採用目前分支的第二段作答。
    b = bank()
    if any(i.startswith("S2-") for i in ans):
        dirs = direction_rule(st)["dirs"]
        plan = plan_stage2(st, dirs)
        allowed = set(plan["mandatory"] + plan["optional"] + plan["t2"])
        if "D11" in dirs:
            for g in SEA_AIR:
                fam = b.sea[g]
                allowed.update(fam["T1"][:1] + fam["PREF"][:2])
                if sea_trigger(g, ans):
                    allowed.update(fam["T1"][1:] + fam["PREF"][2:] + fam["T6"])
        st["ans"] = {i:v for i,v in ans.items() if not i.startswith("S2-") or i in allowed}
    # 第三層：只採用目前仍往下問的群的作答（原作答保留在 session，紀錄照存）。
    if any(i in b.s3_ids for i in st["ans"]):
        dirs = direction_rule(st)["dirs"]
        plan = plan_stage2(st, dirs)
        allowed = {i for d in dirs for g in stage3_groups(st, d, plan) for i in s3_items(g)}
        st["ans"] = {i: v for i, v in st["ans"].items() if i not in b.s3_ids or i in allowed}
    return st


@dataclass
class Evidence:
    total: float = 0
    weight: float = 0
    clear: float = 0
    count: int = 0

    def add(self, answer, coefficient=1, ask=None):
        if answer in ("N+", "N-"):
            value, weight = (4 if answer == "N+" else 2), 0.5
        elif type(answer) is int:
            value, weight = answer, 1
        else:
            return
        if ask == "會不會":
            value = min(5, max(1, value - ASK_DO_OFFSET))
        weight *= coefficient
        self.total += value * weight
        self.weight += weight
        self.clear += weight if value != 3 else 0
        self.count += 1

    @property
    def mean(self):
        return self.total / self.weight if self.weight else None

    @property
    def category(self):
        if self.clear >= 1:
            return "skip"
        return "mandatory" if self.weight < GROUP_MIN_WEIGHT else "optional"


def evidence(ids, answers):
    ev = Evidence()
    for i in ids:
        ev.add(answers.get(i), ask=bank().items[i]["ask"])
    return ev


def subject_scores(ans):
    b = bank()
    scores = {}
    for subject, pair in b.subject_items.items():
        like = ans.get(pair["喜歡"])
        conf = ans.get(pair["把握"])
        if type(like) is int and type(conf) is int:
            scores[subject] = W_LIKE * like + W_CONF * conf
        elif type(like) is int:
            scores[subject] = like
        elif type(conf) is int:
            scores[subject] = conf
    return scores


def _s1_order():
    """第一段的題目依出現順序：5 頁興趣卡（每頁 14 個方向的第 k 張）、科目、喜好、把握、風格與取捨、代價。"""
    b = bank()
    return ([b.cards1[d][k] for k in range(CARDS_PER_DIRECTION) for d in b.dir_codes]
            + list(b.subject_ids) + list(b.likes) + list(b.confidence.values())
            + [i for kind in ("T5", "T3", "T4") for i in b.traits if b.items[i]["kind"] == kind]
            + list(b.cost_items))


def _judge_quality(q):
    if q["n_card_int"] < Q_MIN_CARDS:
        return dict(level="normal", noinfo=False, reasons=["資訊不足，不判"])
    if q["modal_share"] >= Q_NOINFO_SHARE - 1e-9 and q["distinct_dirs"] == 0:
        return dict(level="noinfo", noinfo=True, reasons=["興趣卡幾乎全部同一個答案"])
    if (q["pattern"] is not None and q["pattern"] >= Q_PATTERN - 1e-9
            and q["modal_share"] < Q_PATTERN_MODAL_MAX - 1e-9):
        return dict(level="junk", noinfo=False, reasons=["依題目順序有固定規律"])
    sig = []
    if q["both_ends"] >= Q_SIG_BOTH - 1e-9:
        sig.append("興趣卡最喜歡和最不喜歡兩端都很多")
    if q["conflict_dirs"] >= Q_SIG_CONFLICT:
        sig.append("好幾個方向的卡同時有最喜歡和最不喜歡")
    if q["within_sd"] is not None and q["within_sd"] >= Q_SIG_WITHIN - 1e-9:
        sig.append("同一個方向的卡答案差很多")
    if len(sig) >= Q_JUNK_SIGNALS:
        return dict(level="junk", noinfo=False, reasons=sig)
    if len(sig) >= Q_REMIND_SIGNALS:
        return dict(level="remind", noinfo=False, reasons=sig)
    return dict(level="normal", noinfo=False, reasons=sig)


def fast_pages(timing):
    """v1.9 答太快（純函式，不讀檔、不看時鐘）：timing 是每頁作答時間清單，格式同 tester/server.py 的紀錄
    （每頁一筆 dict：stage、n_items、seconds、visits）。
    興趣卡頁的辨認：next_items() 只把第一段 70 張興趣卡排成 stage "s1_cards" 的頁（5 頁，每頁 14 個方向各 1 張），
    科目、喜好、把握、風格、代價與第二、三段都是別的 stage，所以 stage == "s1_cards" 的頁就是整頁都是興趣卡的頁。
    回傳這些頁中 seconds < Q_FAST_SEC_PER_ITEM × n_items（嚴格小於）的頁數；沒有時間紀錄的頁不算；
    timing 不是清單、或沒有任何一筆有效的興趣卡頁時間 → None（不判）。"""
    if not isinstance(timing, (list, tuple)):
        return None
    pages = fast = 0
    for x in timing:
        if not isinstance(x, dict) or x.get("stage") != "s1_cards":
            continue
        sec, n = x.get("seconds"), x.get("n_items")
        if (isinstance(sec, bool) or not isinstance(sec, (int, float)) or not math.isfinite(sec) or sec < 0
                or type(n) is not int or n < 1):
            continue
        pages += 1
        fast += sec < Q_FAST_SEC_PER_ITEM * n
    return fast if pages else None


def quality_flags(answers, timing=None):
    """規則 B v2（純函式）：吃作答字典（題號 → 作答原值），只看第一段，回傳各指標與判定。
    level：normal／remind／junk／noinfo；第一段 70 張興趣卡還沒答完 → normal 並標 not_ready。
    判定只用同一方向 5 張卡內的不一致、70 張卡的兩端分布、作答序列的形式；
    f_ratio、pair_diff、longest_run 等只記錄、不參與判定。
    v1.9：timing（每頁作答時間清單，可省略）→ fast_pages；fast_pages ≥ Q_FAST_PAGES 而且內容判定是 normal
    → 升為 remind、fast 為真。內容判定已是 junk／noinfo 的不變，只多記 fast_pages。沒有 timing 時判定和 v1.8 規則相同。"""
    b = bank()
    order = _s1_order()
    ints = lambda vals: [v for v in vals if type(v) is int and 1 <= v <= 5]
    cards = [i for i in order if i in b.card1_ids]
    seq = [answers[i] for i in order if type(answers.get(i)) is int and b.items[i]["kind"] not in ("T2", "T4")]
    card_vals = ints(answers.get(i) for i in cards)
    n = len(card_vals)
    q = dict(n_card_int=n, n_unclear=sum(answers.get(i) == UNCLEAR for i in order),
             n_not_tried=sum(answers.get(i) in ("N", "N-", "N0", "N+", "U") for i in order))
    counts = Counter(card_vals)
    q["modal_share"] = round(max(counts.values()) / n, 4) if n else None
    mode = counts.most_common(1)[0][0] if n else None
    q["distinct_dirs"] = sum(1 for d in b.dir_codes
                             if mode is not None and (sum(x > mode for x in ints(answers.get(i) for i in b.cards1[d])) >= Q_NOINFO_DISTINCT_CARDS
                                                      or sum(x < mode for x in ints(answers.get(i) for i in b.cards1[d])) >= Q_NOINFO_DISTINCT_CARDS))
    q["share_1"] = round(card_vals.count(1) / n, 4) if n else None
    q["share_5"] = round(card_vals.count(5) / n, 4) if n else None
    q["both_ends"] = round(min(card_vals.count(1), card_vals.count(5)) / n, 4) if n else None
    conflict, groups = 0, []
    for d in b.dir_codes:
        v = ints(answers.get(i) for i in b.cards1[d])
        conflict += (1 in v and 5 in v)
        if len(v) >= 2:
            groups.append(v)
    q["conflict_dirs"] = conflict
    N, k = sum(len(g) for g in groups), len(groups)
    ssw = sum((x - sum(g) / len(g)) ** 2 for g in groups for x in g)
    q["within_sd"] = round(math.sqrt(ssw / (N - k)), 4) if N - k >= 5 else None
    q["f_ratio"] = None   # 只記錄：方向間／方向內離散比
    if k >= 3 and N - k >= 5:
        m = sum(sum(g) for g in groups) / N
        ssb = sum(len(g) * (sum(g) / len(g) - m) ** 2 for g in groups)
        q["f_ratio"] = round((ssb / (k - 1)) / (ssw / (N - k)), 4) if ssw > 0 else (999.0 if ssb > 0 else None)
    diffs = [abs(answers[p["喜歡"]] - answers[p["把握"]]) for p in b.subject_items.values()
             if type(answers.get(p["喜歡"])) is int and type(answers.get(p["把握"])) is int]
    q["pair_diff"] = round(sum(diffs) / len(diffs), 4) if len(diffs) >= 5 else None   # 只記錄
    pat = None
    if len(seq) >= 20 and len(set(seq)) >= 2:
        pat = round(max(sum(seq[i] == seq[i + p] for i in range(len(seq) - p)) / (len(seq) - p) for p in range(2, 7)), 4)
    q["pattern"] = pat
    run = best = 0
    prev = None
    for x in seq:
        run = run + 1 if x == prev else 1
        prev = x
        best = max(best, run)
    q["longest_run"] = best   # 只記錄
    q["not_ready"] = any(i not in answers for i in b.card1_ids)
    if q["not_ready"]:
        q.update(level="normal", noinfo=False, reasons=["第一段興趣卡還沒答完，不判"])
    else:
        q.update(_judge_quality(q))
    q["fast_pages"] = fast_pages(timing)
    q["fast"] = q["fast_pages"] is not None and q["fast_pages"] >= Q_FAST_PAGES and q["level"] == "normal"
    if q["fast"]:
        q.update(level="remind", reasons=q["reasons"] + ["好幾頁興趣卡答得很快"])
    return q


def direction_rule(st):
    b, ans = bank(), st["ans"]
    ss = subject_scores(ans)
    sb_mean = sum(ss.values()) / len(ss) if ss else None
    strengths, interest, subject = {}, {}, {}
    eligible, high_interest, exploring = set(), [], {}
    tb = _tiebreak(st.get("seed", 0))
    evs, compare = {}, {}
    for d in b.dir_codes:
        weighted =[(b.subject_weights[s][d], x) for s, x in ss.items()]
        weight = sum(w for w, _ in weighted)
        sb = None
        if weight >= SB_MIN_WEIGHT:
            sb = sum(w * x for w, x in weighted) / weight
            subject[d] = to100(sb)
        elif d == "D13":
            # 學科欄只記有對應科目的分數；教育方向合成時借用本人平均。
            sb = sb_mean

        ids = b.cards1[d]
        ev = evidence(ids, ans)
        # v1.8 D1 用的比較分數：沒有 S 的方向，興趣當作中間 3 分照同一條公式算（沒有科目分就是 50）。
        compare[d] = to100(W_INTEREST * 3 + (1 - W_INTEREST) * sb) if sb is not None else to100(3)
        if not ev.clear:
            uncertain = sum(ans.get(i) in (3, "N0") for i in ids)
            if uncertain:
                exploring[d] = uncertain
            continue
        interest[d] = to100(ev.mean)
        strengths[d] = to100(W_INTEREST * ev.mean + (1 - W_INTEREST) * sb) if sb is not None else interest[d]
        compare[d] = strengths[d]
        evs[d] = ev
        if ev.weight >= DIR_MIN_WEIGHT and ev.mean >= INTEREST_GUARD - EPS:
            eligible.add(d)
        if ev.weight >= DIR_MIN_WEIGHT and interest[d] >= INTEREST_HIGH_MIN - EPS:
            high_interest.append(d)

    guard_used = INTEREST_GUARD
    if not eligible and INTEREST_GUARD_FALLBACK is not None:
        # 備援：沒有任何方向過 INTEREST_GUARD 時，才用備援門檻重判一次（其他條件不變）。
        eligible = {d for d, ev in evs.items()
                    if ev.weight >= DIR_MIN_WEIGHT and ev.mean >= INTEREST_GUARD_FALLBACK - EPS}
        if eligible:
            guard_used = INTEREST_GUARD_FALLBACK
    personal = evidence(b.card1_ids, ans).mean
    rule = tier_rule(strengths, eligible, personal, tb)
    if INTEREST_GUARD_FALLBACK is not None:
        rule["interest_guard_used"] = guard_used
    ordered = sorted(rule["enter"], key=lambda d: (-strengths[d], tb[d]))
    rule["enter"] = sorted(cap_list(ordered, strengths, PARAMS["LIST_MAX"]))
    if ordered and not rule["enter"]:
        rule.update(tier="none", tier_case="tie_over_max")
    rule["also"] = sorted(eligible.intersection(rule["also"]) - set(rule["enter"]))
    unclear = sum(ans.get(i) == UNCLEAR for i in b.card1_ids) >= UNCLEAR_MAX
    # v1.8 第一層分數太平均：D1＝有 S 的方向裡最高 S − 14 個方向比較分數的中位數。
    d1_median = statistics.median(compare.values())
    d1 = max(strengths.values()) - d1_median if strengths else None
    flat_stop = d1 is not None and d1 < FLAT1_STOP - EPS and not unclear
    if flat_stop and rule["enter"]:
        rule.update(enter=[], also=[], tier="none", tier_case="flat1_stop")
    rule.update(D1=d1, D1_median=d1_median, flat1_stop=flat_stop)
    # v1.8 規則 B：無資訊 → 拿掉列出的方向、不自動往下問（原本是 all_low／too_many_unclear 的照舊）。
    # v1.9：答太快只會把 normal 升為 remind，不影響這裡列出的方向。
    quality = quality_flags(ans, st.get("timing"))
    noinfo_cleared = quality["noinfo"] and not unclear and bool(rule["enter"])
    if noinfo_cleared:
        rule.update(enter=[], also=[], tier="none", tier_case="quality_noinfo")
    rule["quality"] = quality
    if unclear:
        rule.update(enter=[], also=[], tier="none")
    dirs = [] if unclear else sorted(rule["enter"] or st.get("self_selected", []))
    excluded = set(dirs + rule["also"])
    high = sorted((d for d in high_interest if d not in excluded), key=lambda d: (-interest[d], tb[d]))
    if unclear:
        kind = "too_many_unclear"
    elif rule["enter"]:
        kind = "directions"
    elif dirs:
        kind = "self_selected"
    elif personal is not None and personal <= 2 and not noinfo_cleared:
        kind = "all_low"
    else:
        kind = "undifferentiated"
    rule.update(dirs=dirs, S=strengths, I=interest, SB=subject, M=personal, SBbar=sb_mean,
                subject_scores=ss, eligible=sorted(eligible), unclear=unclear, result_type=kind,
                info_insufficient=clear_card_count(ans) < CLEAR_MIN_ALL,
                interest_high=[] if unclear else high[:INTEREST_HIGH_MAX],
                explore=sorted(exploring, key=lambda d: (-exploring[d], tb[d]))[:3])
    return rule


def sources(st):
    b, ans = bank(), st["ans"]
    src = defaultdict(Evidence)
    for i in ans:
        if i not in b.item_groups or b.items[i]["kind"] != "T1":
            continue
        for g in b.item_groups[i]:
            src[g].add(ans[i], 1 / len(b.item_groups[i]), b.items[i]["ask"])
    return src


def plan_stage2(st, dirs=None, *, count_stage1=True):
    """依第一段的群分來源安排第二段；有幾題就排幾題。"""
    b = bank()
    dirs = sorted(direction_rule(st)["dirs"] if dirs is None else dirs)
    src = sources(st) if count_stage1 else defaultdict(Evidence)
    mandatory, optional, picks = [], [], []
    for d in dirs:
        picks.extend(b.picks[d])
        for g in b.dir_groups[d]:
            if g in SEA_AIR:
                continue
            ev = src[g]
            if ev.category == "mandatory":
                mandatory.append(b.cards[g])
            elif ev.category == "optional":
                optional.append((ev.weight, ev.clear, d, g, b.cards[g]))
    optional = [row[-1] for row in sorted(optional)]
    return dict(mandatory=mandatory, optional=optional, t2=picks)


def sea_stats(g, ans, src=None, basic_only=False):
    family = bank().sea[g]
    ev = copy.copy(src) if src and not basic_only else Evidence()
    interest = family["T1"][:1] if basic_only else family["T1"]
    prefs = family["PREF"][:2] if basic_only else family["PREF"]
    for i in interest:
        ev.add(ans.get(i), ask=bank().items[i]["ask"])
    vals = [ans[i] for i in prefs if type(ans.get(i)) is int]
    p = sum(vals)/len(vals) if vals else None
    if ev.weight and vals:
        raw = SEA_AIR_W_INTEREST * ev.mean + SEA_AIR_W_PREF * p
    else:
        raw = ev.mean if ev.weight else p
    return dict(I=ev.mean, P=p, R=raw, weight=ev.weight, pref_count=len(vals),
                count=ev.count+len(vals), eligible=raw is not None and raw >= GROUP_LIST_MIN_RAW
                and (ev.weight >= GROUP_MIN_WEIGHT or len(vals) >= 2))


def sea_trigger(g, ans):
    fam = bank().sea[g]
    if any(i not in ans for i in fam["T1"][:1] + fam["PREF"][:2]):
        return []
    stats = sea_stats(g, ans, basic_only=True)
    reasons = []
    if ans[fam["T1"][0]] in (4, 5, "N+"):
        reasons.append("interest")
    if stats["P"] is not None and stats["P"] >= 4:
        reasons.append("preference")
    if stats["R"] is not None and stats["R"] >= 3.5:
        reasons.append("combined")
    return reasons


def t2_adjustments(ids, ans):
    totals, counts = Counter(), Counter()
    for i in ids:
        pair = ans.get(i)
        if isinstance(pair, dict):
            for opt in bank().items[i]["t2_options"]:
                g = opt["group"]
                totals[g] += T2_ADJ * ((pair["most"] == g) - (pair["least"] == g))
                counts[g] += 1
    return {g: totals[g]/n for g, n in counts.items()}


def group_stats(st, d, count_stage1=True):
    b, ans = bank(), st["ans"]
    src = sources(st) if count_stage1 else defaultdict(Evidence)
    stats = {}
    for g in b.dir_groups[d]:
        ev = src[g]
        if g in SEA_AIR:
            stats[g] = sea_stats(g, ans, ev)
        else:
            ev.add(ans.get(b.cards[g]), ask=b.items[b.cards[g]]["ask"])
            stats[g] = dict(R=ev.mean, count=ev.count, weight=ev.weight,
                            eligible=ev.weight >= GROUP_MIN_WEIGHT and ev.mean >= GROUP_LIST_MIN_RAW)
    return stats


def listed(stats, adjustments):
    scores = {g: s["R"] + adjustments.get(g, 0) for g,s in stats.items() if s["eligible"]}
    order = sorted(scores, key=lambda g: (-scores[g], g))
    def within_cutoff(group, ranked):
        if len(ranked) <= GROUP_LIST_MAX:
            return True
        cutoff = scores[ranked[GROUP_LIST_MAX-1]] - GROUP_LIST_CLOSE_GAP
        return scores[group] >= cutoff - EPS

    # 航海與飛行各自和一般工程群比較，避免其中一群的作答擠掉另一群。
    ordinary = [g for g in order if g not in SEA_AIR]
    if not any(g in SEA_AIR for g in order):
        return [g for g in order if within_cutoff(g, order)]
    admitted = {g for g in ordinary if within_cutoff(g, order)}
    for g in SEA_AIR:
        if g in scores and within_cutoff(g, [k for k in order if k in ordinary or k == g]):
            admitted.add(g)
    return [g for g in order if g in admitted]


def expand_groups(stats, adjustments, notes=None, keep=None):
    """往下問第三層的候選：listed() 列出的群裡，和最高的列出群差 ≤GROUP_EXPAND_GAP。
    keep（v1.6 修正）：先只留下會出題的群（例如 s3_askable）再取名額；比較基準仍是全部列出群的最高分，
    所以不分岔的群即使最高也不佔名額，但門檻以它為準。
    名額 GROUP_EXPAND_MAX；切在同分 → 同分都帶，最多 GROUP_EXPAND_TIE_MAX；超過就只取到那批同分之前；
    最高那一批本身就超過 → 照代碼取前 GROUP_EXPAND_MAX 群，並在 notes 記一筆。"""
    groups = listed(stats, adjustments)
    if not groups:
        return []
    scores = {g: stats[g]["R"] + adjustments.get(g, 0) for g in groups}
    top = max(scores.values())
    close = [g for g in groups if top - scores[g] <= GROUP_EXPAND_GAP + EPS and (keep is None or keep(g))]
    if not close:
        return []
    picked = cap_list(close, scores, GROUP_EXPAND_MAX, GROUP_EXPAND_TIE_MAX)
    if not picked:
        first = scores[close[0]]
        tied = sorted(g for g in close if abs(scores[g] - first) <= EPS)
        picked = tied[:GROUP_EXPAND_MAX]
        if notes is not None:
            notes.append(dict(case="top_tie_over_max", tied=tied, picked=picked))
    return picked


def s3_askable(g):
    """有 2 支以上分支、而且至少一支有題目的群才出第三層題。"""
    b = bank()
    codes = b.group_branches[g]
    return len(codes) >= 2 and any(b.branch_cards[c] for c in codes)


def s3_items(g):
    """一群一頁：先各分支的第 1 張，再各分支的第 2 張……"""
    b = bank()
    cards = [b.branch_cards[c] for c in b.group_branches[g]]
    return [ids[k] for k in range(max(map(len, cards), default=0)) for ids in cards if len(ids) > k]


def stage3_groups(st, d, plan, notes=None):
    stats = group_stats(st, d)
    # v1.6 修正：先濾出會出題的群再取名額，不分岔或沒題的群不佔名額。
    return expand_groups(stats, t2_adjustments(plan["t2"], st["ans"]), notes, s3_askable)


def t2_settled(st, d, ids):
    b, ans = bank(), st["ans"]
    pending = [i for i in ids if i not in ans]
    if not pending:
        return False
    # 工程方向在挑一挑之後，還可能收到航海與飛行的額外作答。
    if d == "D11" and any(sea_trigger(g, ans) for g in SEA_AIR):
        return False
    stats = group_stats(st, d)
    baseline = listed(stats, t2_adjustments(ids, ans))
    if len(baseline) <= 1 and sum(s["eligible"] for s in stats.values()) <= 1:
        return True
    possibilities, product_size = [], 1
    for i in pending:
        codes = [o["group"] for o in b.items[i]["t2_options"]] + ["same"]
        variants = [dict(most=m, least=l) for m in codes for l in codes if m != l or m == "same"]
        variants.append("?")
        possibilities.append(variants)
        product_size *= len(variants)
    if product_size > PARAMS["ENUM_CAP"]:
        return False
    for values in itertools.product(*possibilities):
        trial = {**ans, **dict(zip(pending, values))}
        if listed(stats, t2_adjustments(ids, trial)) != baseline:
            return False
    return True


def optional_settled(st, iid):
    """只有在所有合法答案都不會改變對外結果時，才略過可選卡。"""
    b = bank()
    if clear_card_count(st["ans"]) >= CLEAR_MIN_ALL:
        return False
    group = b.rows[iid]["group"]
    ev = sources(st)[group]
    if not ev.count:
        return False
    ask = b.items[iid]["ask"]
    values = (1, 2, 3, 4, 5, "N-", "N0", "N+", "?") if ask == "喜歡" else (1, 2, 3, 4, 5, "?")
    for v in values:
        trial = copy.copy(ev)
        trial.add(v, ask=ask)
        if trial.mean >= GROUP_LIST_MIN_RAW:
            return False
    return True


def schedule(st, rule, plan):
    b, ans = bank(), st["ans"]
    pages = []
    def page(stage, ids, intro, heading=""):
        pending = [i for i in ids if i not in ans]
        if pending:
            pages.append((stage, pending, intro, heading))
    for d in rule["dirs"]:
        cards = [i for i in plan["mandatory"] + plan["optional"] if b.rows[i]["direction"] == d]
        sea = SEA_AIR if d == "D11" else ()
        if PARAMS["EARLY_ARITH"]:
            cards = [i for i in cards if i not in plan["optional"] or not optional_settled(st, i)]
        for g in sea:
            cards.append(b.cards[g])
        page("s2_cards", cards, b.intro["s2"].split("挑一挑")[0].rstrip() + "\n" + b.intro["T1"])
        page("s2_pref", [i for g in sea for i in b.sea[g]["PREF"][:2]], b.intro["PREF"])
        ids = [i for i in plan["t2"] if b.rows[i]["direction"] == d]
        # 興趣卡和偏好題答完後，才檢查能否略過挑一挑。
        if not (PARAMS["EARLY_ARITH"] and not any(i not in ans for i in cards)
                and all(i in ans for g in sea for i in b.sea[g]["PREF"][:2])
                and t2_settled(st, d, ids)):
            page("s2_t2", ids, b.intro["s2"])
        for g in sea:
            if sea_trigger(g, ans):
                fam = b.sea[g]
                page("s2_extra", fam["T1"][1:], b.intro["T1"])
                page("s2_extra", fam["PREF"][2:], b.intro["PREF"])
                page("s2_extra", fam["T6"], b.intro["extra_cost"], b.groups[g]["科系群"] + "：這一行真的會遇到的事")
        # 第三層：排在這個方向的第二段全部頁面之後；第二段還沒答完時，這裡是依目前作答的預估。
        for g in stage3_groups(st, d, plan):
            page("s3_cards", s3_items(g), S3_INTRO, S3_HEADING.format(group=b.groups[g]["科系群"]))
    return pages


def next_items(session):
    b, st = bank(), _active_state(session)
    ans = st["ans"]
    pages = []

    def page(stage, ids, intro, heading=""):
        pending = [i for i in ids if i not in ans]
        if pending:
            pages.append((stage, pending, intro, heading))

    for k in range(CARDS_PER_DIRECTION):
        intro = b.intro["T1"]
        if k == 0:
            intro = b.intro["start"] + "\n" + intro
        heading = f"第一段・第 {k + 1} 頁／共 {CARDS_PER_DIRECTION} 頁"
        page("s1_cards", [b.cards1[d][k] for d in b.dir_codes], intro, heading)

    rule = direction_rule(st)
    if not rule["unclear"]:
        page("subjects", b.subject_ids, SUBJECT_INTRO)
        page("likes", b.likes, b.intro["LIKE"])
        page("confidence", b.confidence.values(), b.intro["T7"])
        for kind in ("T5", "T3", "T4"):
            page("traits", [i for i in b.traits if b.items[i]["kind"] == kind], b.intro[kind])
        page("costs", b.cost_items, b.intro["T6"])
    if pages:
        remaining = sum(len(p[1]) for p in pages) + (0 if rule["unclear"] else STAGE2_MEDIAN)
    else:
        pages = schedule(st, rule, plan_stage2(st, rule["dirs"]))
        remaining = sum(len(p[1]) for p in pages)
    stage, ids, intro, heading = pages[0] if pages else ("END", [], "", "")
    result = dict(stage=stage, items=ids, answered=sum(v != UNCLEAR for v in ans.values()),
                  remaining_estimate=remaining, intro_text=intro, heading=heading)
    check_text(result)
    return result


def clear_card_count(ans):
    return sum(ans.get(i) in (1, 2, 4, 5, "N-", "N+") for i in bank().card1_ids)


def info_stats(ans):
    b = bank()
    denom, middle = Counter(), Counter()
    for i, v in ans.items():
        # 第三層作答不算進中間項比例，前兩層的資訊提醒不因多答第三層而改變。
        if type(v) is int and b.items[i]["kind"] not in ("T2", "T4") and i not in b.s3_ids:
            block = b.rows[i]["block"]
            denom[block] += 1
            middle[block] += v == 3
    total = sum(denom.values())
    clear = clear_card_count(ans)
    ratio = sum(middle.values()) / total if total else 0
    return dict(clear_basic=clear, middle_count=sum(middle.values()), five_level_count=total,
                middle_ratio=ratio, by_block={k: middle[k]/n for k,n in denom.items()},
                insufficient=clear < CLEAR_MIN_ALL or ratio >= MIDDLE_RATIO_HIGH)


def trait_result(ans):
    b = bank()
    scores, rank, labels = {}, [], {}
    for i in b.traits:
        value = ans.get(i)
        kind, facet = b.items[i]["kind"], i.split("-")[2]
        if kind in ("T5", "T3") and type(value) is int:
            scores[facet] = value if T35_POLARITY[facet] == "右" else 6-value
            if facet == "PAY":
                scores["PAS"] = 6-scores["PAY"]
            if facet == "BAL":
                scores["ACH"] = 6-scores["BAL"]
        elif kind == "T4" and isinstance(value, list):
            rank = value
            labels = {o["code"]: o["label"] for o in b.items[i]["choices"]}
    points = {k: (3-rank.index(k) if k in rank else 0) for k in RANK_CODES}
    pay = scores.get("PAY", 3)
    conflict = bool(rank and ((pay < 3 and rank[0] == "PAY") or (pay > 3 and rank[0] == "PAS")))
    if "HLP" in rank:
        scores["HLP"] = 5
    ts = {k: dict(t=v, lean="high" if v>=4 else "low" if v<=2 else "mid") for k,v in scores.items()}
    sentences = [SUMMARY_TEXT[k][s["lean"]] for k,s in ts.items()
                 if k in SUMMARY_TEXT and s["lean"] != "mid" and not (conflict and k in ("PAY", "PAS"))]
    top = [labels[k] for k in rank[:2] if not (conflict and k in ("PAY", "PAS"))]
    if top:
        sentences.append("在這幾件事裡，你最在乎的是" + "、".join(top) + "。")
    income = INCOME_OUTLOOK_NOTE if pay >= 4 or "PAY" in rank[:2] else ""
    return ts, dict(available=bool(scores or rank), sentences=sentences, passion_note=""), income, points


def common_notes(ans, d, groups):
    """每個方向只分配一次共用提醒，跨群合計最多兩句。"""
    b = bank()
    matches = []
    for i in b.cost_items:
        if ans.get(i) in (1, 2):
            r = b.rows[i]
            targets = [g for g in groups if g in split_codes(r["group"])]
            direction = d in split_codes(r["direction"])
            if direction or targets:
                matches.append((ans[i], i, direction, targets))
    notes, by_group = [], defaultdict(list)
    for value, i, direction, targets in sorted(matches)[:2]:
        key = "cost_note_hard" if value == 1 else "cost_note_not_ok"
        text = b.texts[key].format(代價=b.rows[i]["stem"])
        if direction:
            notes.append(text)
        for g in targets:
            by_group[g].append(text)
    return notes, by_group, bool(matches)


def direction_card(d, ans, groups=(), show_likes=True):
    b = bank()
    card = _dir_card(d)
    liked, disliked = [], []
    for i in b.likes:
        r = b.rows[i]
        mapped = d in split_codes(r["direction"]) or any(g.startswith(d+"-") for g in split_codes(r["group"]))
        if mapped:
            if ans.get(i) in (4, 5):
                liked.append(r["stem"])
            elif ans.get(i) == 1:
                disliked.append(r["stem"])
    if not show_likes or sum(ans.get(i) == 5 for i in b.likes) >= LIKES_MANY_LIKE:
        liked = []
    liked = liked[:3]
    notes, by_group, has_cost = common_notes(ans, d, groups)
    if disliked and not has_cost:
        notes.append(f"你在喜好清單說很不喜歡『{disliked[0]}』，這個方向常會碰到，可以先多了解。")
    card.update(like_notes=dict(items=liked, text="你在喜好清單也說喜歡：" + "、".join(f"『{s}』" for s in liked) if liked else ""),
                dislike_notes=dict(items=list(notes), text="\n".join(notes)), cost_notes=notes)
    return card, by_group


def result_group(g, stats, ans, ts, notes):
    b = bank()
    block = group_block(g, stats["count"] == 1)
    label, marks, gaps, _ = group_trait_output(g, ts)
    costs = copy.deepcopy(b.costs.get(g, []))
    block.update(trait_label=label, trait_marks=marks, trait_gaps=gaps, costs=costs,
                 one_item_note=FIXED_TEXT["one_item_note"] if stats["count"] == 1 else "",
                 costs_foreign_note=b.texts["costs_foreign_note"] if any(c["foreign_only"] for c in costs) else None,
                 costs_empty_note=None if costs else b.texts["costs_empty_note"])
    special = []
    if g in SEA_AIR:
        block["entry"] = copy.deepcopy(b.entry[g])
        if sea_trigger(g, ans):
            for value,i in sorted((ans[i], i) for i in b.sea[g]["T6"] if ans.get(i) in (1, 2)):
                key = "cost_note_hard" if value == 1 else "cost_note_not_ok"
                special.append(b.texts[key].format(代價=b.rows[i]["stem"]))
    block["cost_notes"] = (special + notes)[:2]
    if g in b.intros:
        block["group_intro"] = b.intros[g]
    return block


def attach_branches(block, ans, asked):
    """在列出的科系群加上 branches、branch_note，科系類加 branch_code；回傳分支分數（只給 _debug）。"""
    b = bank()
    g = block["group_code"]
    codes = sorted(b.group_branches[g])
    classes, units = Counter(), Counter()
    for c in block["classes"]:
        code = c["branch_code"] = b.class_branch[c["class_code"]]
        classes[code] += 1
        units[code] += len(c["units"])
    complete = asked and all(i in ans for i in s3_items(g))
    scores = {c: evidence(b.branch_cards[c], ans) for c in codes if b.branch_cards[c]} if complete else {}
    eligible = {c: ev.mean for c, ev in scores.items()
                if ev.weight >= BRANCH_MIN_WEIGHT - EPS and ev.mean >= BRANCH_MIN_RAW - EPS}
    top = max(eligible.values(), default=None)
    preferred = sorted((c for c in eligible if eligible[c] >= top - BRANCH_CLOSE_GAP - EPS),
                       key=lambda c: (-eligible[c], c))

    def status(c):
        if len(codes) == 1:
            return "single"
        if c in preferred:
            return "preferred"
        return "other" if c in scores else "not_asked"

    block["branches"] = [dict(branch_code=c, branch_name=b.branches[c]["name"],
                              branch_description=b.branches[c]["description"], status=status(c),
                              class_count=classes[c], unit_count=units[c])
                         for c in preferred + [c for c in codes if c not in preferred]]
    if len(codes) == 1:
        note = ""
    elif len(preferred) >= 2 and len(preferred) == len(scores):
        # v1.8：可以先看的剛好是這一群全部有題目的分支 → 喜好差不多
        note = BRANCH_NOTE["all_similar"]
    elif preferred:
        note = BRANCH_NOTE["preferred"].format(names="、".join(b.branches[c]["name"] for c in preferred))
        if len(preferred) < len(codes):
            note += BRANCH_NOTE["others_below"]
    elif complete:
        note = BRANCH_NOTE["none_eligible"]
    elif asked:   # 有往下問、但第三段還沒答完
        note = BRANCH_NOTE["incomplete"]
    else:
        note = BRANCH_NOTE["not_asked"]
    block["branch_note"] = note
    return {c: ev.mean for c, ev in scores.items()}


def _display_score(rule, d):
    def integer(value):
        return None if value is None else math.floor(value + 0.5 + EPS)

    subject = rule["SB"].get(d)
    overall = d == "D13" and subject is None and rule["SBbar"] is not None
    if overall:
        subject = to100(rule["SBbar"])
    return dict(strength=integer(rule["S"].get(d)), interest=integer(rule["I"].get(d)),
                subject=integer(subject), subject_overall=overall)


def _attach_result_scores(res, rule, order_key):
    scores = {d: _display_score(rule, d) for d in bank().dir_codes}
    labels = SCORE_TEXT["labels"]
    statuses = {}
    for key, status in (("directions", "listed"), ("also_consider", "also"),
                        ("interest_high_directions", "interest_high")):
        for card in res[key]:
            d = card["direction_code"]
            statuses[d] = status
            strength = scores[d]["strength"]
            line = f"{labels['strength']} {strength} 分（{labels['max']}）" if strength is not None else ""
            card["score"] = dict(scores[d], text=line)

    if res["result_type"] in ("incomplete", "too_many_unclear") or not rule["S"]:
        return
    strengths = rule["S"]
    lowest = min((strengths[d] for d in rule["dirs"] if d in strengths), default=None)
    for d in sorted(bank().dir_codes, key=order_key):
        status = statuses.get(d, "other")
        note = ""
        if d not in strengths:
            note = "這個方向的興趣卡，你大多選中間、沒試過或看不懂，這次算不出分數。"
        elif status in ("other", "interest_high") and lowest is not None and strengths[d] >= lowest and d not in rule["eligible"]:
            note = "分數不低，但興趣卡的作答還沒到『有點喜歡／應該會』，所以沒有列在上面。"
        res["score_overview"].append(dict(direction_code=d, direction_name=bank().directions[d]["名稱"],
                                          **scores[d], status=status, status_text=SCORE_STATUS[status], note=note))


def build_result(session):
    b, st = bank(), _active_state(session)
    ans = st["ans"]
    rule = direction_rule(st)
    plan = plan_stage2(st, rule["dirs"])
    tb = _tiebreak(st["seed"])

    def order_key(d):
        # 無分數使用相同鍵，穩定排序會保留傳入清單的原順序。
        return (-rule["S"][d], tb[d]) if d in rule["S"] else (math.inf, 0)

    display_dirs = sorted(rule["dirs"], key=order_key)
    page = next_items(session)
    complete = page["stage"] == "END"
    info = info_stats(ans)
    ts, summary, income, points = trait_result(ans)
    t, tier = b.texts, rule["tier"]
    kind = rule["result_type"]
    if page["stage"] in ("s1_cards", "subjects") and not rule["unclear"]:
        kind = "incomplete"
    variant = "undifferentiated_broad" if (rule["M"] or 0) >= 4 else "undifferentiated_flat"
    screen = SCREEN_TEXT.get(kind, SCREEN_TEXT[variant])
    title = dict(title="", body="", next="", variant="")
    d1 = rule["D1"]
    quality = rule["quality"]
    # v1.8 規則 B：可能亂答／提醒 → 照樣列出，但不顯示「高」（標題用「還不明顯」那一組；tier 欄位不改）。
    capped = quality["level"] in ("junk", "remind")
    # v1.8：高、中級的標題改由 D1 決定「還不明顯」（tier 欄位與列出規則不變）；低級文字不變。
    unclear_tendency = kind == "directions" and tier != "low" and (
        capped or (d1 is not None and d1 < FLAT1_GAP - EPS))
    if kind == "directions":
        suffix = "_" + PARAMS["LOW_TEXT_VARIANT"] if tier == "low" else ""
        text_tier = "low" if tier == "low" else "mid" if unclear_tendency else "high"
        names = "、".join(b.directions[d]["名稱"] for d in display_dirs)
        for key in ("title", "body", "next"):
            title[key] = t[f"tier_{text_tier}_{key}{suffix}"].replace("{directions}", names)
        title["variant"] = suffix.lstrip("_")
        screen = title["title"]
    flat_stop = rule["flat1_stop"] and kind == "undifferentiated"
    noinfo = quality["noinfo"] and kind == "undifferentiated"
    if noinfo:
        screen = QUALITY_TEXT["noinfo"]
    elif flat_stop:
        screen = FLAT1_TEXT
    if kind == "incomplete":
        screen = BANNER_TEXT[kind]
    res = dict(engine_version=ENGINE_VERSION, complete=complete, result_type=kind, screen_text=screen,
               score_text=copy.deepcopy(SCORE_TEXT), score_overview=[],
               tier=TIER_ZH[tier], tier_text=title, directions=[], also_consider=[], direction_cards=[],
               trait_summary=summary, income_outlook_note=income, common_footer=t["common_footer"],
               self_select_max=2, region_filter_options=list(REGION_ORDER), fixed_text=dict(FIXED_TEXT),
               banners=[] if complete else [dict(type="incomplete", text=BANNER_TEXT["incomplete"])],
               multi_direction_note=MULTI_DIR_NOTE if len(rule["dirs"]) >= 3 else "",
               likes_note=LIKES_NEUTRAL_NOTE if sum(ans.get(i)==3 for i in b.likes) >= LIKES_MANY_NEUTRAL else "",
               dislike_neutral_note="", confident_directions=[], explore_directions=[], interest_high_directions=[],
               info_insufficient_note=t["info_insufficient_note"] if info["insufficient"] else "")
    res["fixed_text"]["data_source"] = FIXED_TEXT["data_source"].replace("2,444 個系", f"{b.n_units_visible:,} 個系")
    res["unclear_tendency"] = unclear_tendency
    res["confidence_capped"] = capped
    if capped:   # 提醒放在 banners 最前面，不擋人；v1.9 因答太快而來的提醒用答太快那一句
        text = QUALITY_FAST_TEXT if quality["fast"] else QUALITY_TEXT[quality["level"]]
        res["banners"].insert(0, dict(type="quality_" + quality["level"], text=text))
    if kind == "undifferentiated":
        res["screen_variant"] = "quality_noinfo" if noinfo else "flat1_stop" if flat_stop else variant
    if kind not in ("directions", "self_selected") or tier in ("mid","low") or info["insufficient"]:
        res["direction_cards"] = [direction_card(d, ans, show_likes=False)[0] for d in b.dir_codes]
    dbg = {k: rule[k] for k in ("I", "SB", "S", "subject_scores", "SBbar", "eligible", "M", "tier_case")}
    if "interest_guard_used" in rule:   # 只有打開備援參數時才記
        dbg["interest_guard_used"] = rule["interest_guard_used"]
    dbg.update(D1=d1, flat1_stop=bool(rule["flat1_stop"]), quality=copy.deepcopy(quality))
    dbg.update(info=info, s2_plan=plan, sea_air={}, group_scores={}, s3_groups={}, s3_tie_overflow={}, branch_scores={},
               s3_files=list(b.s3_files),
               likes={i: ans[i] for i in b.likes if i in ans}, rank_points=points,
               missing_files=list(b.missing_files), group_costs_sea_air_duplicate=b.group_costs_sea_air_duplicate)
    if kind not in ("incomplete", "too_many_unclear"):
        res["also_consider"] = [direction_card(d, ans)[0] for d in sorted(rule["also"], key=order_key) if d not in rule["dirs"]]
        res["interest_high_directions"] = [direction_card(d, ans)[0] for d in rule["interest_high"]]
        if res["interest_high_directions"]:
            res.update(interest_high_box_title=t["interest_high_box_title"], interest_high_box_body=t["interest_high_box_body"])
        res["explore_directions"] = [direction_card(d, ans)[0] for d in rule["explore"]]
        confident = [d for d,s in rule["S"].items() if s < COMBO_HIGH_MIN and d not in rule["dirs"] + rule["also"]
                     and ans.get(b.confidence[d]) in (4,5)]
        res["confident_directions"] = [b.directions[d]["名稱"] for d in sorted(confident, key=lambda d: (-ans[b.confidence[d]], tb[d]))[:2]]
        for d in display_dirs:
            stats = group_stats(st, d)
            groups = listed(stats, t2_adjustments(plan["t2"], ans))
            card, group_notes = direction_card(d, ans, groups)
            subjects = [s for s, weights in b.subject_weights.items() if weights[d] == 1]
            card["subject_note"] = t["subject_note_prefix"] + "、".join(subjects) if subjects else ""
            card.update(included_by="answers" if rule["enter"] else "self_selected",
                        combo=None, combo_text="", starter_steps=[])
            if d in rule["enter"] and rule["S"][d] >= COMBO_HIGH_MIN:
                v = ans.get(b.confidence[d])
                combo = "pursue" if v in (4, 5) else "develop" if v in (1,2) else "unknown"
                card["combo"] = combo
                card["combo_text"] = t["combo_"+combo] if combo != "unknown" else t["combo_untried"] if v == "N" else ""
                if combo == "develop":
                    card["starter_steps"] = b.steps[d][:2]
                    if card["starter_steps"]:
                        card["starter_steps_lead"] = t["starter_steps_lead"]
            card["groups"] = [result_group(g, stats[g], ans, ts, group_notes[g]) for g in groups]
            overflow = []
            asked = stage3_groups(st, d, plan, overflow)
            dbg["s3_groups"][d] = asked
            if overflow:
                dbg["s3_tie_overflow"][d] = overflow
            for block in card["groups"]:
                dbg["branch_scores"].update(attach_branches(block, ans, block["group_code"] in asked))
            card["other_groups"] = [dict(group_code=g, group_name=b.groups[g]["科系群"], group_description=b.groups[g]["白話說明"])
                                    for g in b.dir_groups[d] if g not in groups]
            card["stage2_status"] = "assessed" if any(s["count"] for s in stats.values()) else "not_started"
            eligible_groups = {g for g, s in stats.items() if s["eligible"]}
            flat_groups = len(groups) >= GROUPS_FLAT_MIN or (len(groups) >= GROUPS_FLAT_ALL_MIN
                                                            and eligible_groups <= set(groups))
            card["groups_flat_note"] = GROUPS_FLAT_NOTE if flat_groups else ""
            card["groups_note"] = "" if groups else"這個方向底下的科系群，目前沒有特別突出的；可以每一群都看看。"
            res["directions"].append(card)
            dbg["group_scores"].update({g:s["R"] for g,s in stats.items()})
            if d == "D11":
                for g in SEA_AIR:
                    reasons = sea_trigger(g, ans)
                    dbg["sea_air"][g] = dict(**stats[g], triggered=bool(reasons), reasons=reasons)
    if res["explore_directions"]:
        res["explore_box_body"] = t["explore_box_body"]
    if res["confident_directions"]:
        res.update(confident_box_title=t["confident_box_title"], confident_box_body=t["confident_box_body"])
    _attach_result_scores(res, rule, order_key)
    attach_salary(res)
    check_text(res, True)
    res["_debug"] = dbg
    return res


def record_payload(session):
    """保留全部合法作答的原值，分數與結果依目前選擇的方向計算。"""
    st = _normalize(session)
    result = build_result(session)
    dbg = result["_debug"]
    summary = {k: [card["direction_code"] for card in result[k]]
               for k in ("directions", "also_consider", "interest_high_directions")}
    summary.update(result_type=result["result_type"], tier=result["tier"], self_selected=st["self_selected"],
                   branches_preferred={g["group_code"]: [x["branch_code"] for x in g["branches"]
                                                         if x["status"] == "preferred"]
                                       for card in result["directions"] for g in card["groups"]})
    scores = {}
    for key in ("S", "I", "SB"):
        # 和測試向量採用同一個四捨五入規則，小數第二位為 5 一律進位。
        scores[key] = {d: math.floor(dbg[key][d] * 10 + 0.5 + EPS) / 10
                       if d in dbg[key] else None for d in bank().dir_codes}
    scores.update(subject_scores=dbg["subject_scores"], M=dbg["M"],
                  branch={c: (None if m is None else math.floor(m * 10 + 0.5 + EPS) / 10)
                          for c, m in sorted(dbg["branch_scores"].items())})
    raw = session.get("answers", session)
    return dict(engine_version=ENGINE_VERSION, bank_version=BANK_VERSION,
                answers={i: copy.deepcopy(raw[i]) for i in st["ans"]}, result=summary,
                quality={k: copy.deepcopy(dbg["quality"][k])
                         for k in ("level", "noinfo", "not_ready", "reasons", "fast", "fast_pages", *QUALITY_KEYS)},
                scores=dict(scores, D1=None if dbg["D1"] is None else math.floor(dbg["D1"] * 10 + 0.5 + EPS) / 10))
