"""
MiraBackTest.py
===============
回測引擎模組 — 供 AppMira.py 呼叫，不含任何 Streamlit UI。

對外公開介面（AppMira 會 import 的所有名稱）：
  PARAMS_FILE          — 歷史 JSON 檔路徑常數
  PARAM_META           — FBP 參數元資料 dict
  CCI_PARAM_META       — CCI 參數元資料 dict
  default_params()     — FBP 預設參數 dict
  cci_default_params() — CCI 預設參數 dict
  load_history()       — 從 JSON 讀取歷史紀錄
  save_history()       — 將歷史紀錄寫入 JSON
  append_to_history()  — 新增一筆紀錄（含重複防護）
  run_backtest()       — FBP 模擬回測，回傳績效 dict
  run_backtest_cci()   — CCI 模擬回測，回傳績效 dict
  score()              — 綜合評分函式（自動迭代用）
  _shift_params_meta() — 依任意 PARAM_META 移動參數（通用）
  iterate_auto()       — FBP 自動選最佳方向迭代
  iterate_up()         — FBP 參數上調一步並回測
  iterate_down()       — FBP 參數下調一步並回測
  iterate_auto_cci()    — CCI 自動選最佳方向迭代
  iterate_up_cci()      — CCI 參數上調一步並回測
  iterate_down_cci()    — CCI 參數下調一步並回測
  MZ_PARAM_META         — MZ MTV Bottom 參數元資料 dict
  mz_default_params()   — MZ 預設參數 dict
  run_backtest_mz()     — MZ 模擬回測，回傳績效 dict
  iterate_auto_mz()     — MZ 自動選最佳方向迭代
  iterate_up_mz()       — MZ 參數上調一步並回測
  iterate_down_mz()     — MZ 參數下調一步並回測
  RSI_PARAM_META        — RSI > 70 策略參數元資料 dict
  rsi_default_params()  — RSI 預設參數 dict
  run_backtest_rsi()    — RSI 模擬回測，回傳績效 dict
  iterate_auto_rsi()    — RSI 自動選最佳方向迭代
  iterate_up_rsi()      — RSI 參數上調一步並回測
  iterate_down_rsi()    — RSI 參數下調一步並回測
  EMA_PARAM_META        — EMA Pullback Daily 參數元資料 dict
  ema_default_params()  — EMA 預設參數 dict
  run_backtest_ema()    — EMA 模擬回測，回傳績效 dict
  iterate_auto_ema()    — EMA 自動選最佳方向迭代
  iterate_up_ema()      — EMA 參數上調一步並回測
  iterate_down_ema()    — EMA 參數下調一步並回測
  MR_PARAM_META         — BTC Mean Reversion 參數元資料 dict
  mr_default_params()   — MR 預設參數 dict
  run_backtest_mr()     — MR 模擬回測，回傳績效 dict
  iterate_auto_mr()     — MR 自動選最佳方向迭代
  iterate_up_mr()       — MR 參數上調一步並回測
  iterate_down_mr()     — MR 參數下調一步並回測
  VPC_PARAM_META        — VPC-BB 價差拒絕指標參數元資料 dict
  vpc_default_params()  — VPC 預設參數 dict
  run_backtest_vpc()    — VPC 模擬回測（只做空），回傳績效 dict
  iterate_auto_vpc()    — VPC 自動選最佳方向迭代
  iterate_up_vpc()      — VPC 參數上調一步並回測
  iterate_down_vpc()    — VPC 參數下調一步並回測
"""

import pandas as pd
import numpy as np
import json
import os
from datetime import datetime
from copy import deepcopy

from indicators.fbp_oscillator import build_fbp_oscillator
from indicators.cci_regime import compute_cci_regime
from indicators.mz_mtv_bottom import _compute_ama, _atr, _swma
from indicators.rsi_cross_70 import build_rsi_cross_70_chart
from indicators.ema_pullback_daily import build_ema_pullback_daily_chart
from indicators.btc_mean_reversion import build_btc_mean_reversion_chart
from indicators.vpc_bb_spread import compute_vpc_bb_spread

# ============================================================
# 常數
# ============================================================
PARAMS_FILE = "fbp_params_history.json"

# ── 每個參數的 (預設值, 最小值, 最大值, 步長, 中文說明) ──────────────────
PARAM_META = {
    "len_rsi":        (14,   5,   50,  1,   "RSI 計算週期"),
    "lookback_fb":    (5,    2,   30,  1,   "假突破比對前 N 根 K 棒"),
    "pressure_decay": (10,   3,   50,  1,   "壓力衰減週期"),
    "len_bb":         (20,   5,  100,  1,   "布林帶週期"),
    "mult_bb":        (2.0,  0.5, 5.0, 0.1, "布林帶標準差倍數"),
    "short_thresh":   (58,   50,  85,  1,   "做空 FBP 閾值"),
    "long_thresh":    (42,   15,  50,  1,   "做多 FBP 閾值"),
}

def default_params() -> dict:
    """回傳 FBP 所有參數的出廠預設值。"""
    return {k: v[0] for k, v in PARAM_META.items()}

# ── CCI Regime Oscillator 參數元資料 ──────────────────────────────────────
# auto_param 用 bool 處理，不放入 PARAM_META（迭代不觸碰它）
CCI_PARAM_META = {
    "cci_len":       (20,    5,  80,  1,   "CCI 長度"),
    "norm_len":      (100,  20, 300,  5,   "Normalization Lookback"),
    "regime_thresh": (20,    5,  40,  1,   "Regime Threshold (±)"),
    "ob_level":      (60,   50,  90,  1,   "極端超買位"),
    "os_level":      (-60, -90, -50,  1,   "極端超賣位"),
}

def cci_default_params() -> dict:
    """回傳 CCI 所有參數的出廠預設值。"""
    return {k: v[0] for k, v in CCI_PARAM_META.items()}

# ── MZ MTV Bottom 參數元資料 ──────────────────────────────────────────────
MZ_PARAM_META = {
    "ama_length":   (365,  50, 700,  5,   "AMA 長度"),
    "maj_length":   (100,  10, 250,  5,   "Major 均線長度"),
    "min_length":   (50,    5, 150,  5,   "Minor 均線長度"),
    "atr_mult":     (20.0, 5.0, 50.0, 0.5, "ATR 距離乘數"),
    "env_atr":      (40,   10, 100,  5,   "ATR 計算長度"),
}

def mz_default_params() -> dict:
    """回傳 MZ MTV Bottom 所有參數的出廠預設值。"""
    return {k: v[0] for k, v in MZ_PARAM_META.items()}

# ── RSI 超買做空／超賣做多策略參數元資料 ─────────────────────────────────
RSI_PARAM_META = {
    "rsi_length":    (14,   5,  50,  1,   "RSI 計算週期"),
    "overbought":    (70,  55,  95,  1,   "超買做空 RSI 閾值"),
    "oversold":      (30,   5,  45,  1,   "超賣做多 RSI 閾值"),
    "exit_level":    (50,  40,  60,  1,   "RSI 回歸平倉閾值"),
}

def rsi_default_params() -> dict:
    """回傳 RSI 超買做空／超賣做多策略的出廠預設值。"""
    return {k: v[0] for k, v in RSI_PARAM_META.items()}

# ── EMA Pullback Daily 參數元資料 ────────────────────────────
EMA_PARAM_META = {
    "ema_fast":      (50,   10,  100, 5,   "快線 EMA 週期"),
    "ema_slow":      (200,  50,  400, 10,  "慢線 EMA 週期"),
    "adx_thresh":    (20,   10,   40, 1,   "ADX 趨勢強度閾值"),
    "rsi_low":       (45,   30,   60, 1,   "RSI 進場下限"),
    "rsi_high":      (75,   60,   85, 1,   "RSI 進場上限"),
    "atr_sl":        (1.5,  0.5,  4.0, 0.1, "止損 ATR 倍數"),
    "atr_tp":        (4.0,  1.0,  8.0, 0.1, "止盈 ATR 倍數"),
    "trail_trigger": (2.0,  1.0,  4.0, 0.1, "追蹤止損觸發 ATR 倍數"),
}

def ema_default_params() -> dict:
    """回傳 EMA Pullback Daily 所有參數的出廠預設值。"""
    return {k: v[0] for k, v in EMA_PARAM_META.items()}

# ── BTC Mean Reversion 參數元資料 ────────────────────────────
MR_PARAM_META = {
    "ema_len":       (200,  50,  400, 10,  "EMA 趨勢過濾週期"),
    "rsi_long":      (20,    5,   40,  1,  "做多 RSI 上限（低於此值）"),
    "rsi_short":     (65,   55,   85,  1,  "做空 RSI 下限（高於此值）"),
    "stoch_long":    (25,    5,   45,  1,  "做多 Stoch 上限（低於此值）"),
    "stoch_short":   (75,   55,   95,  1,  "做空 Stoch 下限（高於此值）"),
    "ema_pct":       (0.95, 0.80, 1.0, 0.01, "做多 EMA 容差比例（close > EMA × 此值）"),
    "atr_sl":        (1.5,  0.5,  4.0, 0.1, "止損 ATR 倍數"),
    "atr_tp":        (3.0,  1.0,  8.0, 0.1, "止盈 ATR 倍數"),
}

def mr_default_params() -> dict:
    """回傳 BTC Mean Reversion 所有參數的出廠預設值。"""
    return {k: v[0] for k, v in MR_PARAM_META.items()}

# ── VPC-BB 價差拒絕指標參數元資料 ────────────────────────────
# 依據使用者提供的研究報告（3.2節核心發現），只做空。
# 報告本身沒有給進出場規格，stop_loss_pct/take_profit_pct/max_hold_bars
# 為框架起始猜測值，務必自行用迭代按鈕重新調整。
VPC_PARAM_META = {
    "vpc_period":           (280, 100, 500, 10,  "VPC 中樞滾動視窗(根)"),
    "bb_period":            (30,   10, 100,  1,  "BB 中軌 SMA 週期"),
    "rally_lookback_bars":  (6,     2,  20,  1,  "回看漲幅根數"),
    "rally_threshold_pct":  (0.5, 0.1, 3.0, 0.1, "漲幅觸發門檻(%)"),
    "stop_loss_pct":        (1.0, 0.2, 5.0, 0.1, "停損(%)"),
    "take_profit_pct":      (0.6, 0.1, 5.0, 0.1, "停利(%)"),
    "max_hold_bars":        (24,   4, 100,  1,  "最大持倉根數"),
}

def vpc_default_params() -> dict:
    """回傳 VPC-BB 價差拒絕指標所有參數的出廠預設值。"""
    return {k: v[0] for k, v in VPC_PARAM_META.items()}




# ============================================================
# JSON 歷史紀錄 I/O
# ============================================================

def load_history() -> list:
    """從 PARAMS_FILE 讀取歷史紀錄，檔案不存在或損壞時回傳空清單。"""
    if os.path.exists(PARAMS_FILE):
        try:
            with open(PARAMS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []

def save_history(history: list):
    """將歷史紀錄序列化寫入 PARAMS_FILE。"""
    with open(PARAMS_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)

def append_to_history(
    params: dict,
    label: str,
    metrics: dict,
    history: list,
    symbol: str,
    timeframe: str,
    skip_if_duplicate: bool = False,
    strategy: str = "",
) -> tuple[list, bool]:
    """
    新增一筆紀錄到歷史清單。

    Parameters
    ----------
    params            : 本次參數 dict
    label             : 顯示標籤（可後續改名）
    metrics           : run_backtest() 回傳的績效 dict
    history           : 現有歷史清單（in-place 修改後回傳）
    symbol            : 幣種，如 "BTC/USDT"
    timeframe         : 時間週期，如 "1h"
    skip_if_duplicate : True 時若與同 symbol/tf/strategy 最後一筆參數完全相同則跳過
    strategy          : 指標名稱（用於多指標隔離歷史紀錄）

    Returns
    -------
    (updated_history, was_saved)
      was_saved = False 表示因重複而跳過，True 表示已正常寫入
    """
    if skip_if_duplicate:
        same_ctx = [r for r in history
                    if r.get("symbol") == symbol
                    and r.get("timeframe") == timeframe
                    and r.get("strategy", strategy) == strategy]
        if same_ctx:
            last_p = same_ctx[-1]["params"]
            if all(
                abs(float(last_p.get(k, 0)) - float(params.get(k, 0))) < 1e-9
                for k in params
            ):
                return history, False

    record = {
        "id":        datetime.now().strftime("%Y%m%d_%H%M%S"),
        "label":     label,
        "created":   datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "symbol":    symbol,
        "timeframe": timeframe,
        "strategy":  strategy,
        "params":    deepcopy(params),
        "metrics":   deepcopy(metrics),
    }
    history.append(record)
    save_history(history)
    return history, True

# ============================================================
# 回測引擎
# ============================================================

def run_backtest(df: pd.DataFrame, params: dict) -> dict:
    """
    對 df 執行一次完整模擬回測，回傳績效指標 dict。

    策略規則：
      做多：long_signal 觸發 → 收盤進場，short_signal 或 FBP 穿越 50 向下出場
      做空：short_signal 觸發 → 收盤進場，long_signal 或 FBP 穿越 50 向上出場
      同一時間只允許單向持倉，前倉未平不開新倉。
      不含手續費與滑點。

    Returns
    -------
    dict with keys:
      total_trades, win_rate, total_pnl, avg_pnl,
      max_drawdown, profit_factor, trades
    """
    df2 = df.copy()

    # 強制整數型別，避免 pandas rolling(window=float) 報錯
    core_params = {
        "len_rsi":        int(params["len_rsi"]),
        "lookback_fb":    int(params["lookback_fb"]),
        "pressure_decay": int(params["pressure_decay"]),
        "len_bb":         int(params["len_bb"]),
        "mult_bb":        float(params["mult_bb"]),
    }
    df2 = build_fbp_oscillator(df2, **core_params)

    # 用自訂閾值重算訊號（覆蓋 fbp_oscillator 內建閾值）
    st_thresh = float(params["short_thresh"])
    lt_thresh = float(params["long_thresh"])
    df2["short_signal"] = (
        (df2["fbp"] < df2["fbp_upper"]) &
        (df2["fbp"].shift(1) >= df2["fbp_upper"].shift(1)) &
        (df2["fbp"] > st_thresh)
    )
    df2["long_signal"] = (
        (df2["fbp"] > df2["fbp_lower"]) &
        (df2["fbp"].shift(1) <= df2["fbp_lower"].shift(1)) &
        (df2["fbp"] < lt_thresh)
    )

    df2 = df2.dropna().reset_index(drop=True)

    trades    = []
    position  = None
    entry_px  = 0.0
    entry_idx = 0

    for i, row in df2.iterrows():
        close = row["close"]
        fbp   = row["fbp"]

        if position is None:
            if row["long_signal"]:
                position, entry_px, entry_idx = "long", close, i
            elif row["short_signal"]:
                position, entry_px, entry_idx = "short", close, i

        elif position == "long":
            if row["short_signal"] or (fbp < 50 and df2["fbp"].iloc[i - 1] >= 50):
                pnl = (close - entry_px) / entry_px * 100
                trades.append({"side": "long", "entry": entry_px, "exit": close,
                                "pnl_pct": pnl, "bars": i - entry_idx})
                position = None

        elif position == "short":
            if row["long_signal"] or (fbp > 50 and df2["fbp"].iloc[i - 1] <= 50):
                pnl = (entry_px - close) / entry_px * 100
                trades.append({"side": "short", "entry": entry_px, "exit": close,
                                "pnl_pct": pnl, "bars": i - entry_idx})
                position = None

    if not trades:
        return {
            "total_trades": 0, "win_rate": 0.0, "total_pnl": 0.0,
            "avg_pnl": 0.0, "max_drawdown": 0.0, "profit_factor": 0.0,
            "trades": [],
        }

    df_t = pd.DataFrame(trades)
    wins   = df_t[df_t["pnl_pct"] > 0]
    losses = df_t[df_t["pnl_pct"] <= 0]

    gross_profit = wins["pnl_pct"].sum()         if len(wins)   > 0 else 0.0
    gross_loss   = abs(losses["pnl_pct"].sum())  if len(losses) > 0 else 1e-9

    cum      = df_t["pnl_pct"].cumsum()
    max_dd   = (cum - cum.cummax()).min()

    return {
        "total_trades":  len(df_t),
        "win_rate":      round(len(wins) / len(df_t) * 100, 2),
        "total_pnl":     round(df_t["pnl_pct"].sum(), 4),
        "avg_pnl":       round(df_t["pnl_pct"].mean(), 4),
        "max_drawdown":  round(max_dd, 4),
        "profit_factor": round(gross_profit / gross_loss, 4),
        "trades":        df_t.to_dict("records"),
    }

# ============================================================
# 評分 & 迭代邏輯
# ============================================================

def score(metrics: dict) -> float:
    """
    綜合評分（越高越好），供 iterate_auto() 比較三組參數使用。

    公式：
      Score = total_pnl × 0.4
            + win_rate  × 0.3
            + profit_factor × 20 × 0.2
            + max_drawdown  × 0.1   （負數，自然壓低分數）

    如需調整評分偏好，直接修改此函式的加權係數即可。
    """
    if metrics["total_trades"] == 0:
        return -9999.0
    return (
        metrics["total_pnl"]        * 0.4
        + metrics["win_rate"]       * 0.3
        + metrics["profit_factor"]  * 20 * 0.2
        + metrics["max_drawdown"]   * 0.1
    )

def _shift_params_meta(params: dict, param_meta: dict, direction: int) -> dict:
    """
    通用版參數步長移動，接受任意 param_meta 定義。

    direction = +1 → 上調；direction = -1 → 下調
    整數型參數維持 int，浮點型維持 float。
    os_level 為負數，上調代表「往 0 靠近」（數值增大），邏輯正確。
    """
    new_p = deepcopy(params)
    for k, (_, lo, hi, step, _label) in param_meta.items():
        if k not in params:
            continue
        clipped = max(lo, min(hi, params[k] + direction * step))
        new_p[k] = int(round(clipped)) if isinstance(step, int) else float(round(clipped, 10))
    return new_p

def _shift_params(params: dict, direction: int) -> dict:
    """FBP 專用包裝，呼叫通用版 _shift_params_meta。"""
    return _shift_params_meta(params, PARAM_META, direction)

def iterate_auto(
    df: pd.DataFrame, current_params: dict
) -> tuple[dict, dict, str]:
    """
    同時測試 current / up / down 三組參數，回傳得分最高者。

    Returns
    -------
    (best_params, best_metrics, direction_label)
      direction_label: "自動迭代（保持原參數）" | "自動迭代（參數上調）" | "自動迭代（參數下調）"
    """
    candidates = {
        "current": current_params,
        "up":      _shift_params(current_params, +1),
        "down":    _shift_params(current_params, -1),
    }
    best_key, best_score = "current", -9999.0
    results = {}
    for key, p in candidates.items():
        m = run_backtest(df, p)
        results[key] = (p, m)
        s = score(m)
        if s > best_score:
            best_score, best_key = s, key

    bp, bm = results[best_key]
    label_map = {
        "current": "自動迭代（保持原參數）",
        "up":      "自動迭代（參數上調）",
        "down":    "自動迭代（參數下調）",
    }
    return bp, bm, label_map[best_key]

def iterate_up(
    df: pd.DataFrame, current_params: dict
) -> tuple[dict, dict]:
    """所有參數上調一步並回測，回傳 (new_params, metrics)。"""
    p = _shift_params(current_params, +1)
    return p, run_backtest(df, p)

def iterate_down(
    df: pd.DataFrame, current_params: dict
) -> tuple[dict, dict]:
    """所有參數下調一步並回測，回傳 (new_params, metrics)。"""
    p = _shift_params(current_params, -1)
    return p, run_backtest(df, p)


# ============================================================
# CCI Regime Oscillator 回測引擎
# ============================================================

def run_backtest_cci(df: pd.DataFrame, params: dict) -> dict:
    """
    對 df 執行 CCI Regime 策略模擬回測，回傳績效指標 dict。

    進場規則：
      做多：extreme_long 訊號（超賣區出現向上轉折）→ 收盤進場
      做空：extreme_short 訊號（超買區出現向下轉折）→ 收盤進場

    出場規則：
      做多出場：extreme_short 觸發 OR CCI 由正轉負（穿越 0 向下）
      做空出場：extreme_long 觸發  OR CCI 由負轉正（穿越 0 向上）

    持倉限制：同時只允許單向持倉，前倉未平不開新倉。
    不含手續費與滑點。
    """
    df2 = df.copy()

    df2 = compute_cci_regime(
        df2,
        timeframe="1h",          # timeframe 在此只影響 auto_param，回測強制關閉
        auto_param=False,         # 回測時永遠使用傳入的自訂參數
        cci_len       = int(params["cci_len"]),
        norm_len      = int(params["norm_len"]),
        regime_thresh = int(params["regime_thresh"]),
        ob_level      = int(params["ob_level"]),
        os_level      = int(params["os_level"]),
    )

    df2 = df2.dropna().reset_index(drop=True)

    trades    = []
    position  = None
    entry_px  = 0.0
    entry_idx = 0

    for i, row in df2.iterrows():
        close = row["close"]
        cci   = row["cci"]
        prev_cci = df2["cci"].iloc[i - 1] if i > 0 else cci

        if position is None:
            if row["extreme_long"]:
                position, entry_px, entry_idx = "long", close, i
            elif row["extreme_short"]:
                position, entry_px, entry_idx = "short", close, i

        elif position == "long":
            exit_now = row["extreme_short"] or (cci < 0 and prev_cci >= 0)
            if exit_now:
                pnl = (close - entry_px) / entry_px * 100
                trades.append({"side": "long", "entry": entry_px, "exit": close,
                                "pnl_pct": pnl, "bars": i - entry_idx})
                position = None

        elif position == "short":
            exit_now = row["extreme_long"] or (cci > 0 and prev_cci <= 0)
            if exit_now:
                pnl = (entry_px - close) / entry_px * 100
                trades.append({"side": "short", "entry": entry_px, "exit": close,
                                "pnl_pct": pnl, "bars": i - entry_idx})
                position = None

    if not trades:
        return {
            "total_trades": 0, "win_rate": 0.0, "total_pnl": 0.0,
            "avg_pnl": 0.0, "max_drawdown": 0.0, "profit_factor": 0.0,
            "trades": [],
        }

    df_t = pd.DataFrame(trades)
    wins   = df_t[df_t["pnl_pct"] > 0]
    losses = df_t[df_t["pnl_pct"] <= 0]

    gross_profit = wins["pnl_pct"].sum()        if len(wins)   > 0 else 0.0
    gross_loss   = abs(losses["pnl_pct"].sum()) if len(losses) > 0 else 1e-9

    cum    = df_t["pnl_pct"].cumsum()
    max_dd = (cum - cum.cummax()).min()

    return {
        "total_trades":  len(df_t),
        "win_rate":      round(len(wins) / len(df_t) * 100, 2),
        "total_pnl":     round(df_t["pnl_pct"].sum(), 4),
        "avg_pnl":       round(df_t["pnl_pct"].mean(), 4),
        "max_drawdown":  round(max_dd, 4),
        "profit_factor": round(gross_profit / gross_loss, 4),
        "trades":        df_t.to_dict("records"),
    }


def iterate_auto_cci(
    df: pd.DataFrame, current_params: dict
) -> tuple[dict, dict, str]:
    """CCI 自動迭代：同時測試 current / up / down，回傳最高分者。"""
    candidates = {
        "current": current_params,
        "up":      _shift_params_meta(current_params, CCI_PARAM_META, +1),
        "down":    _shift_params_meta(current_params, CCI_PARAM_META, -1),
    }
    best_key, best_score = "current", -9999.0
    results = {}
    for key, p in candidates.items():
        m = run_backtest_cci(df, p)
        results[key] = (p, m)
        s = score(m)
        if s > best_score:
            best_score, best_key = s, key

    bp, bm = results[best_key]
    label_map = {
        "current": "自動迭代（保持原參數）",
        "up":      "自動迭代（參數上調）",
        "down":    "自動迭代（參數下調）",
    }
    return bp, bm, label_map[best_key]


def iterate_up_cci(df: pd.DataFrame, current_params: dict) -> tuple[dict, dict]:
    """CCI 參數上調一步並回測。"""
    p = _shift_params_meta(current_params, CCI_PARAM_META, +1)
    return p, run_backtest_cci(df, p)


def iterate_down_cci(df: pd.DataFrame, current_params: dict) -> tuple[dict, dict]:
    """CCI 參數下調一步並回測。"""
    p = _shift_params_meta(current_params, CCI_PARAM_META, -1)
    return p, run_backtest_cci(df, p)


# ============================================================
# MZ MTV Bottom 回測引擎
# ============================================================

def _compute_mz_signals(df: pd.DataFrame, params: dict):
    """
    計算 MZ MTV Bottom 的 AMA + Envelope，回傳進出場訊號序列。

    進場邏輯（對應指標視覺區域）：
      做多：收盤價跌入「底部紅色區」(close < upper_1 且 close > ama)
            且下一根 K 棒收盤價回升至 upper_1 以上 → 底部確認買入
      做空：收盤價進入「頂部藍色區」(close > upper_5)
            且下一根 K 棒收盤價跌回 upper_5 以下 → 頂部確認賣出

    出場邏輯：
      做多出場：收盤價觸及 upper_5 (Fib 0.764) 以上 OR 做空訊號觸發
      做空出場：收盤價跌回 upper_1 (Fib 0.236) 以下 OR 做多訊號觸發
    """
    close  = df["close"].values
    high   = df["high"].values
    low    = df["low"].values

    ama_length = int(params["ama_length"])
    maj_length = int(params["maj_length"])
    min_length = int(params["min_length"])
    atr_mult   = float(params["atr_mult"])
    env_atr    = int(params["env_atr"])

    ma      = _compute_ama(close, ama_length, maj_length, min_length)
    atr_val = _atr(high, low, close, env_atr)
    dev     = atr_mult * atr_val

    # Fib 0.236（底部上緣）與 Fib 0.764（頂部下緣）
    raw_1 = ma + 0.236 * dev
    raw_5 = ma + 0.764 * dev
    upper_1 = _swma(raw_1)
    upper_5 = _swma(raw_5)

    n = len(close)
    long_signal  = np.zeros(n, dtype=bool)
    short_signal = np.zeros(n, dtype=bool)

    for i in range(1, n):
        if np.isnan(upper_1[i]) or np.isnan(upper_5[i]) or np.isnan(ma[i]):
            continue
        prev_c = close[i - 1]
        curr_c = close[i]
        # 做多：前根在底部紅色區（ama < prev_c < upper_1），本根回升至 upper_1 以上
        if (prev_c < upper_1[i - 1]) and (not np.isnan(ma[i - 1])) and (prev_c > ma[i - 1]):
            if curr_c >= upper_1[i]:
                long_signal[i] = True
        # 做空：前根進入頂部藍色區（prev_c > upper_5），本根跌回 upper_5 以下
        if prev_c > upper_5[i - 1] and not np.isnan(upper_5[i - 1]):
            if curr_c <= upper_5[i]:
                short_signal[i] = True

    return long_signal, short_signal, upper_1, upper_5, ma


def run_backtest_mz(df: pd.DataFrame, params: dict) -> dict:
    """
    對 df 執行 MZ MTV Bottom 策略模擬回測，回傳績效指標 dict。

    進場：
      做多：底部確認訊號（從底部紅色區反彈回 Fib 0.236 之上）
      做空：頂部確認訊號（從頂部藍色區跌回 Fib 0.764 之下）

    出場：
      做多出場：價格觸達 Fib 0.764 以上 OR 做空訊號觸發
      做空出場：價格跌回 AMA 以下 OR 做多訊號觸發

    持倉限制：同時只允許單向持倉。不含手續費與滑點。
    """
    df2 = df.copy().reset_index(drop=True)
    long_sig, short_sig, upper_1, upper_5, ma = _compute_mz_signals(df2, params)

    close = df2["close"].values
    trades    = []
    position  = None
    entry_px  = 0.0
    entry_idx = 0

    for i in range(len(df2)):
        c = close[i]
        if np.isnan(upper_1[i]) or np.isnan(upper_5[i]) or np.isnan(ma[i]):
            continue

        if position is None:
            if long_sig[i]:
                position, entry_px, entry_idx = "long", c, i
            elif short_sig[i]:
                position, entry_px, entry_idx = "short", c, i

        elif position == "long":
            exit_now = short_sig[i] or (c >= upper_5[i])
            if exit_now:
                pnl = (c - entry_px) / entry_px * 100
                trades.append({"side": "long", "entry": entry_px, "exit": c,
                                "pnl_pct": pnl, "bars": i - entry_idx})
                position = None

        elif position == "short":
            exit_now = long_sig[i] or (c <= ma[i])
            if exit_now:
                pnl = (entry_px - c) / entry_px * 100
                trades.append({"side": "short", "entry": entry_px, "exit": c,
                                "pnl_pct": pnl, "bars": i - entry_idx})
                position = None

    if not trades:
        return {
            "total_trades": 0, "win_rate": 0.0, "total_pnl": 0.0,
            "avg_pnl": 0.0, "max_drawdown": 0.0, "profit_factor": 0.0,
            "trades": [],
        }

    df_t = pd.DataFrame(trades)
    wins   = df_t[df_t["pnl_pct"] > 0]
    losses = df_t[df_t["pnl_pct"] <= 0]

    gross_profit = wins["pnl_pct"].sum()        if len(wins)   > 0 else 0.0
    gross_loss   = abs(losses["pnl_pct"].sum()) if len(losses) > 0 else 1e-9

    cum    = df_t["pnl_pct"].cumsum()
    max_dd = (cum - cum.cummax()).min()

    return {
        "total_trades":  len(df_t),
        "win_rate":      round(len(wins) / len(df_t) * 100, 2),
        "total_pnl":     round(df_t["pnl_pct"].sum(), 4),
        "avg_pnl":       round(df_t["pnl_pct"].mean(), 4),
        "max_drawdown":  round(max_dd, 4),
        "profit_factor": round(gross_profit / gross_loss, 4),
        "trades":        df_t.to_dict("records"),
    }


def iterate_auto_mz(
    df: pd.DataFrame, current_params: dict
) -> tuple[dict, dict, str]:
    """MZ 自動迭代：同時測試 current / up / down，回傳最高分者。"""
    candidates = {
        "current": current_params,
        "up":      _shift_params_meta(current_params, MZ_PARAM_META, +1),
        "down":    _shift_params_meta(current_params, MZ_PARAM_META, -1),
    }
    best_key, best_score = "current", -9999.0
    results = {}
    for key, p in candidates.items():
        m = run_backtest_mz(df, p)
        results[key] = (p, m)
        s = score(m)
        if s > best_score:
            best_score, best_key = s, key

    bp, bm = results[best_key]
    label_map = {
        "current": "自動迭代（保持原參數）",
        "up":      "自動迭代（參數上調）",
        "down":    "自動迭代（參數下調）",
    }
    return bp, bm, label_map[best_key]


def iterate_up_mz(df: pd.DataFrame, current_params: dict) -> tuple[dict, dict]:
    """MZ 參數上調一步並回測。"""
    p = _shift_params_meta(current_params, MZ_PARAM_META, +1)
    return p, run_backtest_mz(df, p)


def iterate_down_mz(df: pd.DataFrame, current_params: dict) -> tuple[dict, dict]:
    """MZ 參數下調一步並回測。"""
    p = _shift_params_meta(current_params, MZ_PARAM_META, -1)
    return p, run_backtest_mz(df, p)


# ============================================================
# RSI 超買做空／超賣做多策略 回測引擎
# ============================================================

def _calc_rsi_series(close: "pd.Series", length: int) -> "pd.Series":
    """
    Wilder's Smoothing RSI，與 rsi_cross_70.py 邏輯一致。
    回傳與 close 等長的 RSI Series。
    """
    delta = close.diff()
    gain  = delta.where(delta > 0, 0.0).rolling(window=length).mean()
    loss  = (-delta.where(delta < 0, 0.0)).rolling(window=length).mean()

    # Wilder 後段平滑
    gain = gain.copy()
    loss = loss.copy()
    for i in range(length, len(close)):
        g_prev = gain.iloc[i - 1]
        l_prev = loss.iloc[i - 1]
        d_i    = delta.iloc[i]
        gain.iloc[i] = (g_prev * (length - 1) + (d_i if d_i > 0 else 0)) / length
        loss.iloc[i] = (l_prev * (length - 1) + (-d_i if d_i < 0 else 0)) / length

    rs = gain / loss.replace(0, 1e-9)
    return 100 - (100 / (1 + rs))


def run_backtest_rsi(df: pd.DataFrame, params: dict) -> dict:
    """
    簡單 RSI 反轉策略：
      - RSI > overbought：收盤做空
      - RSI < oversold：收盤做多
      - 空單 RSI 向下回到 exit_level：平倉
      - 多單 RSI 向上回到 exit_level：平倉

    只保留一個持倉，訊號不追價、不切換方向，也沒有動態平倉或模式切換。
    """
    df2 = df.copy().reset_index(drop=True)

    rsi_length = int(params["rsi_length"])
    overbought = float(params["overbought"])
    oversold = float(params["oversold"])
    exit_level = float(params["exit_level"])

    rsi = _calc_rsi_series(df2["close"], rsi_length)
    close = df2["close"].values
    rsi_vals = rsi.values

    trades    = []
    position  = None
    entry_px  = 0.0
    entry_idx = 0

    for i in range(1, len(df2)):
        if pd.isna(rsi_vals[i]) or pd.isna(rsi_vals[i - 1]):
            continue

        curr_rsi = rsi_vals[i]
        prev_rsi = rsi_vals[i - 1]
        c        = close[i]

        # ── 開倉判斷：只在超買／超賣區進場 ───────────────────────────────
        if position is None:
            if curr_rsi > overbought:
                position = "short"
                entry_px = c
                entry_idx = i
            elif curr_rsi < oversold:
                position = "long"
                entry_px = c

        # ── 持倉中：RSI 回到中線平倉 ─────────────────────────────────────
        elif position == "short":
            if prev_rsi >= exit_level and curr_rsi < exit_level:
                pnl = (entry_px - c) / entry_px * 100
                trades.append({"side": "short", "entry": entry_px, "exit": c,
                                "pnl_pct": pnl, "bars": i - entry_idx})
                position = None

        elif position == "long":
            if prev_rsi <= exit_level and curr_rsi > exit_level:
                pnl = (c - entry_px) / entry_px * 100
                trades.append({"side": "long", "entry": entry_px, "exit": c,
                                "pnl_pct": pnl, "bars": i - entry_idx})
                position = None

    if not trades:
        return {
            "total_trades": 0, "win_rate": 0.0, "total_pnl": 0.0,
            "avg_pnl": 0.0, "max_drawdown": 0.0, "profit_factor": 0.0,
            "trades": [],
        }

    df_t = pd.DataFrame(trades)
    wins   = df_t[df_t["pnl_pct"] > 0]
    losses = df_t[df_t["pnl_pct"] <= 0]

    gross_profit = wins["pnl_pct"].sum()        if len(wins)   > 0 else 0.0
    gross_loss   = abs(losses["pnl_pct"].sum()) if len(losses) > 0 else 1e-9

    cum    = df_t["pnl_pct"].cumsum()
    max_dd = (cum - cum.cummax()).min()

    return {
        "total_trades":  len(df_t),
        "win_rate":      round(len(wins) / len(df_t) * 100, 2),
        "total_pnl":     round(df_t["pnl_pct"].sum(), 4),
        "avg_pnl":       round(df_t["pnl_pct"].mean(), 4),
        "max_drawdown":  round(max_dd, 4),
        "profit_factor": round(gross_profit / gross_loss, 4),
        "trades":        df_t.to_dict("records"),
    }


def iterate_auto_rsi(
    df: pd.DataFrame, current_params: dict
) -> tuple[dict, dict, str]:
    """RSI 自動迭代：同時測試 current / up / down 數值參數，保留布林選項不變。"""
    candidates = {
        "current": current_params,
        "up":      _shift_params_meta(current_params, RSI_PARAM_META, +1),
        "down":    _shift_params_meta(current_params, RSI_PARAM_META, -1),
    }
    best_key, best_score = "current", -9999.0
    results = {}
    for key, p in candidates.items():
        m = run_backtest_rsi(df, p)
        results[key] = (p, m)
        s = score(m)
        if s > best_score:
            best_score, best_key = s, key

    bp, bm = results[best_key]
    label_map = {
        "current": "自動迭代（保持原參數）",
        "up":      "自動迭代（參數上調）",
        "down":    "自動迭代（參數下調）",
    }
    return bp, bm, label_map[best_key]


def iterate_up_rsi(df: pd.DataFrame, current_params: dict) -> tuple[dict, dict]:
    """RSI 參數上調一步並回測，保留布林選項不變。"""
    p = _shift_params_meta(current_params, RSI_PARAM_META, +1)
    return p, run_backtest_rsi(df, p)


def iterate_down_rsi(df: pd.DataFrame, current_params: dict) -> tuple[dict, dict]:
    """RSI 參數下調一步並回測，保留布林選項不變。"""
    p = _shift_params_meta(current_params, RSI_PARAM_META, -1)
    return p, run_backtest_rsi(df, p)


# ============================================================
# EMA Pullback Daily 回測引擎
# ============================================================

def _calc_ema_pullback_signals(df: pd.DataFrame, params: dict):
    """
    計算 EMA Pullback Daily 的所有指標與進出場訊號。

    進場（做多）：
      - EMA fast > EMA slow（多頭排列）
      - ADX > adx_thresh（趨勢夠強）
      - RSI 介於 [rsi_low, rsi_high]（動能健康）
      - 前根 low < EMA fast，本根 close > EMA fast（回調後收復）

    出場：
      - 價格觸及止損（進場收盤 − atr_sl × ATR）
      - 價格觸及止盈（進場收盤 + atr_tp × ATR）
      - 追蹤止損：當價格先漲超過進場收盤 + trail_trigger × ATR，
        止損線改為「當前收盤 − 1 × ATR」，且只上移不下移。
    """
    df2 = df.copy().reset_index(drop=True)

    ema_fast      = int(params["ema_fast"])
    ema_slow      = int(params["ema_slow"])
    adx_thresh    = float(params["adx_thresh"])
    rsi_low       = float(params["rsi_low"])
    rsi_high      = float(params["rsi_high"])
    atr_sl        = float(params["atr_sl"])
    atr_tp        = float(params["atr_tp"])
    trail_trigger = float(params["trail_trigger"])

    # EMA
    df2["ema_f"] = df2["close"].ewm(span=ema_fast,  adjust=False).mean()
    df2["ema_s"] = df2["close"].ewm(span=ema_slow,  adjust=False).mean()

    # RSI (14 固定，與原始模組一致)
    delta = df2["close"].diff()
    gain  = delta.where(delta > 0, 0.0).rolling(14).mean()
    loss  = (-delta.where(delta < 0, 0.0)).rolling(14).mean()
    df2["rsi"] = 100 - (100 / (1 + gain / loss.replace(0, 1e-9)))

    # ATR (14 固定)
    hl  = df2["high"] - df2["low"]
    hpc = (df2["high"] - df2["close"].shift()).abs()
    lpc = (df2["low"]  - df2["close"].shift()).abs()
    tr  = pd.concat([hl, hpc, lpc], axis=1).max(axis=1)
    df2["atr"] = tr.rolling(14).mean()

    # ADX (14 固定)
    plus_dm  = df2["high"].diff().where(
        lambda x: (x > 0) & (x > -df2["low"].diff()), 0.0)
    minus_dm = (-df2["low"].diff()).where(
        lambda x: (x > 0) & (x > df2["high"].diff()), 0.0)
    tr_s     = tr.rolling(14).mean()
    plus_di  = 100 * (plus_dm.rolling(14).mean() / tr_s)
    minus_di = 100 * (minus_dm.rolling(14).mean() / tr_s)
    dx       = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, 1e-9)
    df2["adx"] = dx.rolling(14).mean()

    # 進場訊號
    df2["trend_ok"]      = (df2["ema_f"] > df2["ema_s"]) & (df2["adx"] > adx_thresh)
    df2["rsi_ok"]        = (df2["rsi"] >= rsi_low) & (df2["rsi"] <= rsi_high)
    df2["pullback_ok"]   = (df2["low"].shift(1) < df2["ema_f"].shift(1)) & (df2["close"] > df2["ema_f"])
    df2["entry_signal"]  = df2["trend_ok"] & df2["rsi_ok"] & df2["pullback_ok"]

    return df2, atr_sl, atr_tp, trail_trigger


def run_backtest_ema(df: pd.DataFrame, params: dict) -> dict:
    """
    EMA Pullback Daily 策略模擬回測（純做多）。

    進場：entry_signal 觸發時以收盤價進場。
    出場：
      1. 觸及止損（進場收盤 − atr_sl × ATR）
      2. 觸及止盈（進場收盤 + atr_tp × ATR）
      3. 追蹤止損（漲超 trail_trigger × ATR 後啟動，止損上移至 close − 1×ATR）
    持倉限制：同時只允許一筆多單，前倉未平不開新倉。
    不含手續費與滑點。
    """
    df2, atr_sl, atr_tp, trail_trigger = _calc_ema_pullback_signals(df, params)
    min_warm = max(int(params["ema_slow"]), 200)

    trades    = []
    position  = False
    entry_px  = 0.0
    entry_idx = 0
    stop_loss   = 0.0
    take_profit = 0.0
    trail_active = False

    for i in range(min_warm, len(df2)):
        row = df2.iloc[i]
        if pd.isna(row["atr"]) or pd.isna(row["adx"]) or pd.isna(row["rsi"]):
            continue

        if not position:
            if row["entry_signal"]:
                position     = True
                entry_px     = row["close"]
                entry_idx    = i
                stop_loss    = entry_px - atr_sl * row["atr"]
                take_profit  = entry_px + atr_tp * row["atr"]
                trail_active = False
        else:
            # 追蹤止損觸發判斷
            if not trail_active and row["high"] >= entry_px + trail_trigger * row["atr"]:
                trail_active = True
            if trail_active:
                new_sl   = row["close"] - row["atr"]
                stop_loss = max(stop_loss, new_sl)

            # 出場判斷
            if row["low"] <= stop_loss or row["high"] >= take_profit:
                if row["low"] <= stop_loss:
                    exit_px = stop_loss
                else:
                    exit_px = take_profit
                pnl = (exit_px - entry_px) / entry_px * 100
                trades.append({
                    "side":    "long",
                    "entry":   round(entry_px, 6),
                    "exit":    round(exit_px, 6),
                    "pnl_pct": round(pnl, 4),
                    "bars":    i - entry_idx,
                    "trail":   trail_active,
                })
                position = False

    if not trades:
        return {
            "total_trades": 0, "win_rate": 0.0, "total_pnl": 0.0,
            "avg_pnl": 0.0, "max_drawdown": 0.0, "profit_factor": 0.0,
            "trades": [],
        }

    df_t = pd.DataFrame(trades)
    wins   = df_t[df_t["pnl_pct"] > 0]
    losses = df_t[df_t["pnl_pct"] <= 0]

    gross_profit = wins["pnl_pct"].sum()        if len(wins)   > 0 else 0.0
    gross_loss   = abs(losses["pnl_pct"].sum()) if len(losses) > 0 else 1e-9

    cum    = df_t["pnl_pct"].cumsum()
    max_dd = (cum - cum.cummax()).min()

    return {
        "total_trades":  len(df_t),
        "win_rate":      round(len(wins) / len(df_t) * 100, 2),
        "total_pnl":     round(df_t["pnl_pct"].sum(), 4),
        "avg_pnl":       round(df_t["pnl_pct"].mean(), 4),
        "max_drawdown":  round(max_dd, 4),
        "profit_factor": round(gross_profit / gross_loss, 4),
        "trades":        df_t.to_dict("records"),
    }


def iterate_auto_ema(
    df: pd.DataFrame, current_params: dict
) -> tuple[dict, dict, str]:
    """EMA Pullback 自動迭代：同時測試 current / up / down，回傳最高分者。"""
    candidates = {
        "current": current_params,
        "up":      _shift_params_meta(current_params, EMA_PARAM_META, +1),
        "down":    _shift_params_meta(current_params, EMA_PARAM_META, -1),
    }
    best_key, best_score = "current", -9999.0
    results = {}
    for key, p in candidates.items():
        m = run_backtest_ema(df, p)
        results[key] = (p, m)
        s = score(m)
        if s > best_score:
            best_score, best_key = s, key

    bp, bm = results[best_key]
    label_map = {
        "current": "自動迭代（保持原參數）",
        "up":      "自動迭代（參數上調）",
        "down":    "自動迭代（參數下調）",
    }
    return bp, bm, label_map[best_key]


def iterate_up_ema(df: pd.DataFrame, current_params: dict) -> tuple[dict, dict]:
    """EMA Pullback 參數上調一步並回測。"""
    p = _shift_params_meta(current_params, EMA_PARAM_META, +1)
    return p, run_backtest_ema(df, p)


def iterate_down_ema(df: pd.DataFrame, current_params: dict) -> tuple[dict, dict]:
    """EMA Pullback 參數下調一步並回測。"""
    p = _shift_params_meta(current_params, EMA_PARAM_META, -1)
    return p, run_backtest_ema(df, p)


# ============================================================
# BTC Mean Reversion (修復 RSI) 回測引擎
# ============================================================

def run_backtest_mr(df: pd.DataFrame, params: dict) -> dict:
    """
    BTC Mean Reversion 策略模擬回測（雙向做多 + 做空）。

    進場：
      做多：RSI < rsi_long AND Stoch_K < stoch_long AND close > EMA × ema_pct
      做空：RSI > rsi_short AND Stoch_K > stoch_short AND close < EMA

    出場（ATR 固定止損止盈，無追蹤）：
      做多：low <= 進場 − atr_sl×ATR  OR  high >= 進場 + atr_tp×ATR
      做空：high >= 進場 + atr_sl×ATR OR  low  <= 進場 − atr_tp×ATR

    持倉限制：同時只允許一筆倉位（多 or 空），前倉未平不開新倉。
    不含手續費與滑點。
    """
    df2 = df.copy().reset_index(drop=True)

    ema_len     = int(params["ema_len"])
    rsi_long    = float(params["rsi_long"])
    rsi_short   = float(params["rsi_short"])
    stoch_long  = float(params["stoch_long"])
    stoch_short = float(params["stoch_short"])
    ema_pct     = float(params["ema_pct"])
    atr_sl      = float(params["atr_sl"])
    atr_tp      = float(params["atr_tp"])

    # ── 指標計算 ─────────────────────────────────────────────
    df2["ema"] = df2["close"].ewm(span=ema_len, adjust=False).mean()

    delta = df2["close"].diff()
    gain  = delta.where(delta > 0, 0.0).rolling(14).mean()
    loss  = (-delta.where(delta < 0, 0.0)).rolling(14).mean()
    df2["rsi"] = 100 - (100 / (1 + gain / loss.replace(0, 1e-9)))

    low14  = df2["low"].rolling(14).min()
    high14 = df2["high"].rolling(14).max()
    df2["stoch_k"] = 100 * (df2["close"] - low14) / (high14 - low14).replace(0, 1e-9)

    tr = pd.concat([
        df2["high"] - df2["low"],
        (df2["high"] - df2["close"].shift()).abs(),
        (df2["low"]  - df2["close"].shift()).abs(),
    ], axis=1).max(axis=1)
    df2["atr"] = tr.rolling(14).mean()

    # ── 訊號 ─────────────────────────────────────────────────
    df2["long_sig"]  = (
        (df2["rsi"] < rsi_long) &
        (df2["stoch_k"] < stoch_long) &
        (df2["close"] > df2["ema"] * ema_pct)
    )
    df2["short_sig"] = (
        (df2["rsi"] > rsi_short) &
        (df2["stoch_k"] > stoch_short) &
        (df2["close"] < df2["ema"])
    )

    min_warm = max(ema_len, 200)
    trades   = []
    position = 0       # 0: 無倉, 1: 多, -1: 空
    entry_px = 0.0
    entry_idx = 0
    cur_sl = 0.0
    cur_tp = 0.0

    for i in range(min_warm, len(df2)):
        row = df2.iloc[i]
        if pd.isna(row["atr"]) or pd.isna(row["rsi"]) or pd.isna(row["stoch_k"]):
            continue

        if position == 0:
            if row["long_sig"]:
                position  = 1
                entry_px  = row["close"]
                entry_idx = i
                cur_sl    = entry_px - atr_sl * row["atr"]
                cur_tp    = entry_px + atr_tp * row["atr"]
            elif row["short_sig"]:
                position  = -1
                entry_px  = row["close"]
                entry_idx = i
                cur_sl    = entry_px + atr_sl * row["atr"]
                cur_tp    = entry_px - atr_tp * row["atr"]

        elif position == 1:
            hit_sl = row["low"]  <= cur_sl
            hit_tp = row["high"] >= cur_tp
            if hit_sl or hit_tp:
                exit_px = cur_sl if hit_sl else cur_tp
                pnl = (exit_px - entry_px) / entry_px * 100
                trades.append({"side": "long", "entry": round(entry_px, 6),
                                "exit": round(exit_px, 6), "pnl_pct": round(pnl, 4),
                                "bars": i - entry_idx})
                position = 0

        elif position == -1:
            hit_sl = row["high"] >= cur_sl
            hit_tp = row["low"]  <= cur_tp
            if hit_sl or hit_tp:
                exit_px = cur_sl if hit_sl else cur_tp
                pnl = (entry_px - exit_px) / entry_px * 100
                trades.append({"side": "short", "entry": round(entry_px, 6),
                                "exit": round(exit_px, 6), "pnl_pct": round(pnl, 4),
                                "bars": i - entry_idx})
                position = 0

    if not trades:
        return {"total_trades": 0, "win_rate": 0.0, "total_pnl": 0.0,
                "avg_pnl": 0.0, "max_drawdown": 0.0, "profit_factor": 0.0, "trades": []}

    df_t = pd.DataFrame(trades)
    wins   = df_t[df_t["pnl_pct"] > 0]
    losses = df_t[df_t["pnl_pct"] <= 0]
    gross_profit = wins["pnl_pct"].sum()        if len(wins)   > 0 else 0.0
    gross_loss   = abs(losses["pnl_pct"].sum()) if len(losses) > 0 else 1e-9
    cum    = df_t["pnl_pct"].cumsum()
    max_dd = (cum - cum.cummax()).min()

    return {
        "total_trades":  len(df_t),
        "win_rate":      round(len(wins) / len(df_t) * 100, 2),
        "total_pnl":     round(df_t["pnl_pct"].sum(), 4),
        "avg_pnl":       round(df_t["pnl_pct"].mean(), 4),
        "max_drawdown":  round(max_dd, 4),
        "profit_factor": round(gross_profit / gross_loss, 4),
        "trades":        df_t.to_dict("records"),
    }


def iterate_auto_mr(df: pd.DataFrame, current_params: dict) -> tuple[dict, dict, str]:
    """MR 自動迭代：同時測試 current / up / down，回傳最高分者。"""
    candidates = {
        "current": current_params,
        "up":      _shift_params_meta(current_params, MR_PARAM_META, +1),
        "down":    _shift_params_meta(current_params, MR_PARAM_META, -1),
    }
    best_key, best_score = "current", -9999.0
    results = {}
    for key, p in candidates.items():
        m = run_backtest_mr(df, p)
        results[key] = (p, m)
        s = score(m)
        if s > best_score:
            best_score, best_key = s, key
    bp, bm = results[best_key]
    label_map = {"current": "自動迭代（保持原參數）",
                 "up": "自動迭代（參數上調）", "down": "自動迭代（參數下調）"}
    return bp, bm, label_map[best_key]


def iterate_up_mr(df: pd.DataFrame, current_params: dict) -> tuple[dict, dict]:
    """MR 參數上調一步並回測。"""
    p = _shift_params_meta(current_params, MR_PARAM_META, +1)
    return p, run_backtest_mr(df, p)


def iterate_down_mr(df: pd.DataFrame, current_params: dict) -> tuple[dict, dict]:
    """MR 參數下調一步並回測。"""
    p = _shift_params_meta(current_params, MR_PARAM_META, -1)
    return p, run_backtest_mr(df, p)


# ============================================================
# VPC-BB 價差拒絕指標回測引擎
# ============================================================

def run_backtest_vpc(df: pd.DataFrame, params: dict) -> dict:
    """
    VPC-BB 價差拒絕指標模擬回測（只做空，見 indicators/vpc_bb_spread.py）。

    進場：reject_setup 觸發（過去 rally_lookback_bars 根漲幅 > 門檻，
          且當下 vpc_mid < bb_mid，缺乏量能背書）。前倉未平不開新倉。

    出場（三選一，先到先出）：
      停損：high 觸及 進場價 × (1 + stop_loss_pct/100)
      停利：low  觸及 進場價 × (1 - take_profit_pct/100)
      時間：持倉滿 max_hold_bars 根，以收盤價出場

    不含手續費與滑點。
    """
    df2 = df.copy().reset_index(drop=True)

    vpc_period           = int(params["vpc_period"])
    bb_period            = int(params["bb_period"])
    rally_lookback_bars  = int(params["rally_lookback_bars"])
    rally_threshold_pct  = float(params["rally_threshold_pct"])
    stop_loss_pct        = float(params["stop_loss_pct"])
    take_profit_pct      = float(params["take_profit_pct"])
    max_hold_bars        = int(params["max_hold_bars"])

    df2 = compute_vpc_bb_spread(
        df2,
        vpc_period=vpc_period,
        bb_period=bb_period,
        rally_lookback_bars=rally_lookback_bars,
        rally_threshold_pct=rally_threshold_pct,
    )

    trades    = []
    position  = False
    entry_px  = 0.0
    entry_idx = 0
    sl_px     = 0.0
    tp_px     = 0.0

    for i in range(1, len(df2)):
        row = df2.iloc[i]

        if not position:
            if bool(row["reject_setup"]):
                position  = True
                entry_px  = row["close"]
                entry_idx = i
                sl_px     = entry_px * (1 + stop_loss_pct / 100)
                tp_px     = entry_px * (1 - take_profit_pct / 100)
        else:
            hit_sl   = row["high"] >= sl_px
            hit_tp   = row["low"]  <= tp_px
            hit_time = (i - entry_idx) >= max_hold_bars

            if hit_sl or hit_tp or hit_time:
                if hit_sl:
                    exit_px = sl_px
                elif hit_tp:
                    exit_px = tp_px
                else:
                    exit_px = row["close"]
                pnl = (entry_px - exit_px) / entry_px * 100
                trades.append({"side": "short", "entry": round(entry_px, 6),
                                "exit": round(exit_px, 6), "pnl_pct": round(pnl, 4),
                                "bars": i - entry_idx})
                position = False

    if not trades:
        return {"total_trades": 0, "win_rate": 0.0, "total_pnl": 0.0,
                "avg_pnl": 0.0, "max_drawdown": 0.0, "profit_factor": 0.0, "trades": []}

    df_t = pd.DataFrame(trades)
    wins   = df_t[df_t["pnl_pct"] > 0]
    losses = df_t[df_t["pnl_pct"] <= 0]
    gross_profit = wins["pnl_pct"].sum()        if len(wins)   > 0 else 0.0
    gross_loss   = abs(losses["pnl_pct"].sum()) if len(losses) > 0 else 1e-9
    cum    = df_t["pnl_pct"].cumsum()
    max_dd = (cum - cum.cummax()).min()

    return {
        "total_trades":  len(df_t),
        "win_rate":      round(len(wins) / len(df_t) * 100, 2),
        "total_pnl":     round(df_t["pnl_pct"].sum(), 4),
        "avg_pnl":       round(df_t["pnl_pct"].mean(), 4),
        "max_drawdown":  round(max_dd, 4),
        "profit_factor": round(gross_profit / gross_loss, 4),
        "trades":        df_t.to_dict("records"),
    }


def iterate_auto_vpc(df: pd.DataFrame, current_params: dict) -> tuple[dict, dict, str]:
    """VPC 自動迭代：同時測試 current / up / down，回傳最高分者。"""
    candidates = {
        "current": current_params,
        "up":      _shift_params_meta(current_params, VPC_PARAM_META, +1),
        "down":    _shift_params_meta(current_params, VPC_PARAM_META, -1),
    }
    best_key, best_score = "current", -9999.0
    results = {}
    for key, p in candidates.items():
        m = run_backtest_vpc(df, p)
        results[key] = (p, m)
        s = score(m)
        if s > best_score:
            best_score, best_key = s, key
    bp, bm = results[best_key]
    label_map = {"current": "自動迭代（保持原參數）",
                 "up": "自動迭代（參數上調）", "down": "自動迭代（參數下調）"}
    return bp, bm, label_map[best_key]


def iterate_up_vpc(df: pd.DataFrame, current_params: dict) -> tuple[dict, dict]:
    """VPC 參數上調一步並回測。"""
    p = _shift_params_meta(current_params, VPC_PARAM_META, +1)
    return p, run_backtest_vpc(df, p)


def iterate_down_vpc(df: pd.DataFrame, current_params: dict) -> tuple[dict, dict]:
    """VPC 參數下調一步並回測。"""
    p = _shift_params_meta(current_params, VPC_PARAM_META, -1)
    return p, run_backtest_vpc(df, p)
