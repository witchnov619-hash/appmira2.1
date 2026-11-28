"""
AppMira.py
==========
主程式入口 — Streamlit UI 中樞

職責：
  - 側邊欄：幣種 / 時間週期 / 技術指標選單
  - Session State 管理（ctx_params / ctx_metrics / history）
  - 資料獲取與快取
  - 呼叫各技術指標模組繪圖
  - 呼叫 MiraBackTest 模組執行回測與迭代
  - 渲染績效儀表板與歷史紀錄管理面板

新增技術指標時只需：
  1. 在 indicators/ 新增模組
  2. 在本檔頂部 import
  3. 在 STRATEGY_LIST 加入名稱
  4. 在「圖表區」的 if/elif 加入對應呼叫
  不需動 MiraBackTest.py 的任何一行。
"""

import streamlit as st
import pandas as pd
from data_fetcher import DataFetcher

# ── 技術指標模組 ────────────────────────────────────────────────────────────
from indicators.fbp_oscillator import build_fbp_chart
from indicators.vegas_200_bv import build_vegas_200_bv_chart
from indicators.cci_regime import build_cci_regime_chart
from indicators.mz_mtv_bottom import build_mz_mtv_bottom_chart
from indicators.rsi_cross_70 import build_rsi_cross_70_chart
from indicators.ema_pullback_daily import build_ema_pullback_daily_chart
from indicators.btc_mean_reversion import build_btc_mean_reversion_chart
from indicators.vpc_bb_spread import build_vpc_bb_spread_chart, build_vpc_bb_exit_chart

# ── 回測 & 迭代引擎 ─────────────────────────────────────────────────────────
from MiraBackTest import (
    PARAMS_FILE,
    PARAM_META,
    CCI_PARAM_META,
    default_params,
    cci_default_params,
    load_history,
    save_history,
    append_to_history,
    run_backtest,
    run_backtest_cci,
    iterate_auto,
    iterate_up,
    iterate_down,
    iterate_auto_cci,
    iterate_up_cci,
    iterate_down_cci,
    MZ_PARAM_META,
    mz_default_params,
    run_backtest_mz,
    iterate_auto_mz,
    iterate_up_mz,
    iterate_down_mz,
    RSI_PARAM_META,
    rsi_default_params,
    run_backtest_rsi,
    iterate_auto_rsi,
    iterate_up_rsi,
    iterate_down_rsi,
    EMA_PARAM_META,
    ema_default_params,
    run_backtest_ema,
    iterate_auto_ema,
    iterate_up_ema,
    iterate_down_ema,
    MR_PARAM_META,
    mr_default_params,
    run_backtest_mr,
    iterate_auto_mr,
    iterate_up_mr,
    iterate_down_mr,
    VPC_PARAM_META,
    vpc_default_params,
    run_backtest_vpc,
    iterate_auto_vpc,
    iterate_up_vpc,
    iterate_down_vpc,
)

# ============================================================
# 策略清單（新增指標時在此追加）
# ============================================================
STRATEGY_LIST = [
    "FBP 假突破壓力震盪指標",
    "Vegas+200+Big Vol 指標",
    "CCI Regime Oscillator 指標",
    "MZ MTV Bottom 指標",
    "RSI 超買做空／超賣做多策略",
    "EMA Pullback Daily",
    "BTC 修復 RSI 均值回歸",
    "VPC-BB 價差拒絕指標",
    # "下一個指標名稱",
]

# 有回測功能的指標白名單（不在此清單的指標，跳過回測儀表板與迭代按鈕）
BACKTEST_STRATEGIES = {
    "FBP 假突破壓力震盪指標",
    "CCI Regime Oscillator 指標",
    "MZ MTV Bottom 指標",
    "RSI 超買做空／超賣做多策略",
    "EMA Pullback Daily",
    "BTC 修復 RSI 均值回歸",
    "VPC-BB 價差拒絕指標",
}

# 各指標專屬的 PARAM_META 對照（決定側邊欄渲染哪套參數面板）
STRATEGY_PARAM_META = {
    "FBP 假突破壓力震盪指標":    PARAM_META,
    "CCI Regime Oscillator 指標": CCI_PARAM_META,
    "MZ MTV Bottom 指標":         MZ_PARAM_META,
    "RSI 超買做空／超賣做多策略": RSI_PARAM_META,
    "EMA Pullback Daily":        EMA_PARAM_META,
    "BTC 修復 RSI 均值回歸":  MR_PARAM_META,
    "VPC-BB 價差拒絕指標":      VPC_PARAM_META,
}

# 各指標專屬的預設參數函式
STRATEGY_DEFAULT_PARAMS = {
    "FBP 假突破壓力震盪指標":    default_params,
    "CCI Regime Oscillator 指標": cci_default_params,
    "MZ MTV Bottom 指標":         mz_default_params,
    "RSI 超買做空／超賣做多策略": rsi_default_params,
    "EMA Pullback Daily":        ema_default_params,
    "BTC 修復 RSI 均值回歸":  mr_default_params,
    "VPC-BB 價差拒絕指標":      vpc_default_params,
}

# ============================================================
# 頁面初始化
# ============================================================
st.set_page_config(page_title="AppMira", layout="wide")
st.title("📊 AppMira — 技術分析 & 自動迭代回測")

# ============================================================
# Session State 初始化
# ============================================================
if "history"        not in st.session_state:
    st.session_state.history      = load_history()
if "last_df"        not in st.session_state:
    st.session_state.last_df      = None
if "last_symbol"    not in st.session_state:
    st.session_state.last_symbol  = ""
if "last_tf"        not in st.session_state:
    st.session_state.last_tf      = ""
# ctx_params / ctx_metrics：以 "SYMBOL_tf" 為 key 各自隔離
if "ctx_params"     not in st.session_state:
    st.session_state.ctx_params   = {}
if "ctx_metrics"    not in st.session_state:
    st.session_state.ctx_metrics  = {}

# ============================================================
# 側邊欄：基礎設定
# ============================================================
st.sidebar.header("📊 基礎設定面板")

symbol = st.sidebar.selectbox(
    "選擇幣種",
    ["BTC/USDT", "ETH/USDT", "BNB/USDT", "SOL/USDT", "OKB/USDT", "DOGE/USDT"],
)
timeframe = st.sidebar.selectbox(
    "選擇時間週期",
    ["15m", "1h", "4h", "1d", "1w"],
)
selected_strategy = st.sidebar.selectbox("選擇技術指標", STRATEGY_LIST)

# ── ctx_key：每個 symbol+tf+strategy 組合獨立存放參數 ─────────────────────
ctx_key = f"{symbol}_{timeframe}_{selected_strategy}"
default_fn = STRATEGY_DEFAULT_PARAMS.get(selected_strategy, default_params)
if ctx_key not in st.session_state.ctx_params:
    st.session_state.ctx_params[ctx_key] = default_fn()

# ── 側邊欄：參數面板（依當前 ctx 顯示與編輯）──────────────────────────────
st.sidebar.divider()

# 預設沿用舊值；只有回測指標才渲染可調參數面板
edited_params = st.session_state.ctx_params[ctx_key]

if selected_strategy in BACKTEST_STRATEGIES:
    st.sidebar.markdown("### ⚙️ 當前參數")
    active_meta = STRATEGY_PARAM_META.get(selected_strategy, PARAM_META)
    edited_params = {}
    for key, (default, lo, hi, step, label) in active_meta.items():
        cur_val = st.session_state.ctx_params[ctx_key][key]
        if isinstance(step, float):
            edited_params[key] = st.sidebar.number_input(
                label,
                min_value=float(lo), max_value=float(hi),
                value=float(cur_val), step=float(step),
                key=f"param_{key}",
            )
        else:
            edited_params[key] = st.sidebar.number_input(
                label,
                min_value=int(lo), max_value=int(hi),
                value=int(cur_val), step=int(step),
                key=f"param_{key}",
            )
st.session_state.ctx_params[ctx_key] = edited_params

# ============================================================
# 資料獲取（幣種或時間框架改變時重新抓取）
# ============================================================
need_refetch = (
    symbol    != st.session_state.last_symbol or
    timeframe != st.session_state.last_tf
)

if need_refetch or st.session_state.last_df is None:
    with st.spinner(f"正在獲取 {symbol} {timeframe} 資料..."):
        fetcher = DataFetcher(limit=1000)
        df_raw  = fetcher.fetch_ohlcv(symbol, timeframe)
        if not df_raw.empty:
            df_raw["timestamp"]           = pd.to_datetime(df_raw["timestamp"])
            st.session_state.last_df      = df_raw
            st.session_state.last_symbol  = symbol
            st.session_state.last_tf      = timeframe
            st.session_state.ctx_metrics.pop(ctx_key, None)

df = st.session_state.last_df

if df is None or df.empty:
    st.error("無法獲取市場資料，請檢查網路狀態或 Binance API 連線。")
    st.stop()

# ============================================================
# 五大迭代回測功能按鈕（僅回測指標顯示）
# ============================================================
st.markdown("---")

if selected_strategy not in BACKTEST_STRATEGIES:
    st.info(f"ℹ️ **{selected_strategy}** 為純顯示指標，不支援回測迭代功能。")
else:
    st.markdown("### 🎛️ 迭代回測控制台")
    col_a, col_b, col_c, col_d, col_e = st.columns(5)

    with col_a:
        if st.button("🤖 自動迭代", use_container_width=True,
                     help="同時測試目前 / 上調 / 下調，自動保留最佳；已是最佳則不寫入重複紀錄"):
            with st.spinner("自動迭代中..."):
                if selected_strategy == "CCI Regime Oscillator 指標":
                    _iter_auto = iterate_auto_cci
                elif selected_strategy == "MZ MTV Bottom 指標":
                    _iter_auto = iterate_auto_mz
                elif selected_strategy == "RSI 超買做空／超賣做多策略":
                    _iter_auto = iterate_auto_rsi
                elif selected_strategy == "EMA Pullback Daily":
                    _iter_auto = iterate_auto_ema
                elif selected_strategy == "BTC 修復 RSI 均值回歸":
                    _iter_auto = iterate_auto_mr
                elif selected_strategy == "VPC-BB 價差拒絕指標":
                    _iter_auto = iterate_auto_vpc
                else:
                    _iter_auto = iterate_auto
                best_p, best_m, direction = _iter_auto(
                    df, st.session_state.ctx_params[ctx_key])
                st.session_state.ctx_params[ctx_key]  = best_p
                st.session_state.ctx_metrics[ctx_key] = best_m
                new_hist, saved = append_to_history(
                    best_p, direction, best_m,
                    st.session_state.history, symbol, timeframe,
                    skip_if_duplicate=True,
                    strategy=selected_strategy,
                )
                st.session_state.history = new_hist
                if not saved:
                    st.toast("⚡ 參數已是最佳，無需更新紀錄。", icon="✅")
                st.rerun()

    with col_b:
        if st.button("⬆️ 向上迭代", use_container_width=True,
                     help="所有參數上調一步並回測"):
            with st.spinner("向上迭代中..."):
                if selected_strategy == "CCI Regime Oscillator 指標":
                    _iter_up = iterate_up_cci
                elif selected_strategy == "MZ MTV Bottom 指標":
                    _iter_up = iterate_up_mz
                elif selected_strategy == "RSI 超買做空／超賣做多策略":
                    _iter_up = iterate_up_rsi
                elif selected_strategy == "EMA Pullback Daily":
                    _iter_up = iterate_up_ema
                elif selected_strategy == "BTC 修復 RSI 均值回歸":
                    _iter_up = iterate_up_mr
                elif selected_strategy == "VPC-BB 價差拒絕指標":
                    _iter_up = iterate_up_vpc
                else:
                    _iter_up = iterate_up
                new_p, new_m = _iter_up(df, st.session_state.ctx_params[ctx_key])
                st.session_state.ctx_params[ctx_key]  = new_p
                st.session_state.ctx_metrics[ctx_key] = new_m
                new_hist, _ = append_to_history(
                    new_p, f"向上迭代 [{symbol} {timeframe}]", new_m,
                    st.session_state.history, symbol, timeframe,
                    strategy=selected_strategy,
                )
                st.session_state.history = new_hist
                st.rerun()

    with col_c:
        if st.button("⬇️ 向下迭代", use_container_width=True,
                     help="所有參數下調一步並回測"):
            with st.spinner("向下迭代中..."):
                if selected_strategy == "CCI Regime Oscillator 指標":
                    _iter_down = iterate_down_cci
                elif selected_strategy == "MZ MTV Bottom 指標":
                    _iter_down = iterate_down_mz
                elif selected_strategy == "RSI 超買做空／超賣做多策略":
                    _iter_down = iterate_down_rsi
                elif selected_strategy == "EMA Pullback Daily":
                    _iter_down = iterate_down_ema
                elif selected_strategy == "BTC 修復 RSI 均值回歸":
                    _iter_down = iterate_down_mr
                elif selected_strategy == "VPC-BB 價差拒絕指標":
                    _iter_down = iterate_down_vpc
                else:
                    _iter_down = iterate_down
                new_p, new_m = _iter_down(df, st.session_state.ctx_params[ctx_key])
                st.session_state.ctx_params[ctx_key]  = new_p
                st.session_state.ctx_metrics[ctx_key] = new_m
                new_hist, _ = append_to_history(
                    new_p, f"向下迭代 [{symbol} {timeframe}]", new_m,
                    st.session_state.history, symbol, timeframe,
                    strategy=selected_strategy,
                )
                st.session_state.history = new_hist
                st.rerun()

    with col_d:
        if st.button("🔄 回復預設", use_container_width=True,
                     help="回復當前 symbol/tf 的參數至出廠預設值"):
            st.session_state.ctx_params[ctx_key] = STRATEGY_DEFAULT_PARAMS.get(selected_strategy, default_params)()
            st.session_state.ctx_metrics.pop(ctx_key, None)
            st.rerun()

    with col_e:
        history     = st.session_state.history
        ctx_history = [
            (i, r) for i, r in enumerate(history)
            if r.get("symbol") == symbol
            and r.get("timeframe") == timeframe
            and r.get("strategy", selected_strategy) == selected_strategy
        ]
        if len(ctx_history) == 0:
            st.button("📂 選擇參數", use_container_width=True, disabled=True,
                      help=f"尚無 {symbol} {timeframe} 的歷史紀錄")
        else:
            load_options = {
                f"[{r['label']}]  {r['created']}  ｜ PnL {r['metrics'].get('total_pnl', 0):.2f}%": i
                for i, r in ctx_history
            }
            chosen_label = st.selectbox(
                "📂 選擇歷史參數",
                options=list(load_options.keys()),
                key="history_select",
                label_visibility="collapsed",
            )
            if st.button("載入選擇的參數", use_container_width=True):
                chosen_idx = load_options[chosen_label]
                rec = history[chosen_idx]
                st.session_state.ctx_params[ctx_key]  = rec["params"]
                st.session_state.ctx_metrics[ctx_key] = rec["metrics"]
                st.rerun()

# ============================================================
# 即時回測 & 績效儀表板（僅回測指標執行）
# ============================================================
if selected_strategy in BACKTEST_STRATEGIES:
    if (ctx_key not in st.session_state.ctx_metrics or
            st.session_state.ctx_metrics[ctx_key] is None):
        with st.spinner("計算回測績效..."):
            if selected_strategy == "CCI Regime Oscillator 指標":
                _run_bt = run_backtest_cci
            elif selected_strategy == "MZ MTV Bottom 指標":
                _run_bt = run_backtest_mz
            elif selected_strategy == "RSI 超買做空／超賣做多策略":
                _run_bt = run_backtest_rsi
            elif selected_strategy == "EMA Pullback Daily":
                _run_bt = run_backtest_ema
            elif selected_strategy == "BTC 修復 RSI 均值回歸":
                _run_bt = run_backtest_mr
            elif selected_strategy == "VPC-BB 價差拒絕指標":
                _run_bt = run_backtest_vpc
            else:
                _run_bt = run_backtest
            st.session_state.ctx_metrics[ctx_key] = _run_bt(
                df, st.session_state.ctx_params[ctx_key])

    metrics = st.session_state.ctx_metrics[ctx_key]

    st.markdown("---")
    st.markdown(f"### 📈 回測績效 — {symbol} {timeframe}")

    m1, m2, m3, m4, m5, m6 = st.columns(6)
    m1.metric("總交易次數",   f"{metrics['total_trades']} 次")
    m2.metric("勝率",         f"{metrics['win_rate']:.1f}%",
              delta="良好 ✅" if metrics["win_rate"] >= 50 else "偏低 ⚠️")
    m3.metric("累積 PnL",     f"{metrics['total_pnl']:.2f}%",
              delta="獲利" if metrics["total_pnl"] > 0 else "虧損",
              delta_color="normal" if metrics["total_pnl"] > 0 else "inverse")
    m4.metric("平均每筆 PnL", f"{metrics['avg_pnl']:.2f}%")
    m5.metric("獲利因子",     f"{metrics['profit_factor']:.2f}",
              delta="良好 ✅" if metrics["profit_factor"] >= 1.5 else "待優化 ⚠️")
    m6.metric("最大回撤",     f"{metrics['max_drawdown']:.2f}%",
              delta_color="inverse")

    if metrics["total_trades"] > 0:
        with st.expander(
            f"📋 交易明細（共 {metrics['total_trades']} 筆，顯示最近 30 筆）",
            expanded=False,
        ):
            trades_df = pd.DataFrame(metrics["trades"]).tail(30).iloc[::-1]
            trades_df["pnl_pct"] = trades_df["pnl_pct"].round(4)
            base_cols = ["side", "entry", "exit", "pnl_pct", "bars"]
            if list(trades_df.columns[:5]) == base_cols:
                trades_df = trades_df[base_cols]
                trades_df.columns = ["方向", "進場價", "出場價", "PnL (%)", "持倉根數"]
            st.dataframe(trades_df, use_container_width=True, hide_index=True)

# ============================================================
# 技術指標圖表（新增指標在此擴充 elif）
# ============================================================
st.markdown("---")
with st.spinner("繪製圖表..."):
    _cp = st.session_state.ctx_params[ctx_key]
    fig = None
    fig2 = None  # 部分指標（如 VPC-BB）會多畫一張輔助圖

    if selected_strategy == "FBP 假突破壓力震盪指標":
        fig = build_fbp_chart(
            df, symbol, timeframe,
            len_rsi        = int(_cp["len_rsi"]),
            lookback_fb    = int(_cp["lookback_fb"]),
            pressure_decay = int(_cp["pressure_decay"]),
            len_bb         = int(_cp["len_bb"]),
            mult_bb        = float(_cp["mult_bb"]),
        )

    elif selected_strategy == "Vegas+200+Big Vol 指標":
        fig = build_vegas_200_bv_chart(df, symbol, timeframe)

    elif selected_strategy == "CCI Regime Oscillator 指標":
        _cp = st.session_state.ctx_params[ctx_key]
        fig = build_cci_regime_chart(
            df, symbol, timeframe,
            auto_param    = False,
            cci_len       = int(_cp["cci_len"]),
            norm_len      = int(_cp["norm_len"]),
            regime_thresh = int(_cp["regime_thresh"]),
            ob_level      = int(_cp["ob_level"]),
            os_level      = int(_cp["os_level"]),
        )

    elif selected_strategy == "MZ MTV Bottom 指標":
        _cp = st.session_state.ctx_params[ctx_key]
        fig = build_mz_mtv_bottom_chart(
            df, symbol, timeframe,
            ama_length = int(_cp["ama_length"]),
            maj_length = int(_cp["maj_length"]),
            min_length = int(_cp["min_length"]),
            atr_mult   = float(_cp["atr_mult"]),
            env_atr    = int(_cp["env_atr"]),
        )

    elif selected_strategy == "RSI 超買做空／超賣做多策略":
        _cp = st.session_state.ctx_params[ctx_key]
        fig = build_rsi_cross_70_chart(
            df, symbol, timeframe,
            rsi_length = int(_cp["rsi_length"]),
            overbought = int(_cp["overbought"]),
            oversold   = int(_cp["oversold"]),
            exit_level = int(_cp["exit_level"]),
        )

    elif selected_strategy == "EMA Pullback Daily":
        fig = build_ema_pullback_daily_chart(df, symbol, timeframe)

    elif selected_strategy == "BTC 修復 RSI 均值回歸":
        fig = build_btc_mean_reversion_chart(df, symbol, timeframe)

    elif selected_strategy == "VPC-BB 價差拒絕指標":
        _cp = st.session_state.ctx_params[ctx_key]
        fig = build_vpc_bb_spread_chart(
            df, symbol, timeframe,
            vpc_period          = int(_cp["vpc_period"]),
            bb_period           = int(_cp["bb_period"]),
            rally_lookback_bars = int(_cp["rally_lookback_bars"]),
            rally_threshold_pct = float(_cp["rally_threshold_pct"]),
        )
        fig2 = build_vpc_bb_exit_chart(
            df, symbol, timeframe,
            vpc_period          = int(_cp["vpc_period"]),
            bb_period           = int(_cp["bb_period"]),
            rally_lookback_bars = int(_cp["rally_lookback_bars"]),
            rally_threshold_pct = float(_cp["rally_threshold_pct"]),
            stop_loss_pct       = float(_cp["stop_loss_pct"]),
            take_profit_pct     = float(_cp["take_profit_pct"]),
            max_hold_bars       = int(_cp["max_hold_bars"]),
        )

    # ── 新增指標範例（取消註解並填入實際模組） ──
    # elif selected_strategy == "下一個指標名稱":
    #     fig = build_xxx_chart(df, symbol, timeframe)

    if fig:
        st.plotly_chart(fig, use_container_width=True, theme=None)
    else:
        st.warning("圖表生成失敗，請確認指標模組是否正確放入 indicators/ 資料夾。")

    if fig2:
        st.markdown("#### 🎯 進出場位置圖（含停損/停利標註）")
        st.plotly_chart(fig2, use_container_width=True, theme=None)

# ============================================================
# 歷史紀錄管理面板
# ============================================================
st.markdown("---")
st.markdown("### 🗂️ 參數歷史紀錄管理")

history = st.session_state.history
ctx_records = [
    (idx, r) for idx, r in enumerate(history)
    if r.get("symbol") == symbol
    and r.get("timeframe") == timeframe
    and r.get("strategy", selected_strategy) == selected_strategy
]

if len(ctx_records) == 0:
    st.info(f"尚無 {symbol} {timeframe} 的歷史紀錄。執行任一迭代按鈕後自動儲存。")
else:
    st.caption(
        f"{symbol} {timeframe} 共 {len(ctx_records)} 筆紀錄 "
        f"| 全部儲存於 `{PARAMS_FILE}`"
    )

    for i, (real_i, rec) in enumerate(reversed(ctx_records)):
        uid = f"{i}_{real_i}"

        with st.expander(
            f"**[{rec['label']}]**  ·  {rec['created']}  ·  "
            f"PnL {rec['metrics'].get('total_pnl', 0):.2f}%  ·  "
            f"勝率 {rec['metrics'].get('win_rate', 0):.1f}%",
            expanded=False,
        ):
            col_left, col_right = st.columns([3, 1])

            with col_left:
                p_rows = []
                rec_meta = STRATEGY_PARAM_META.get(
                    rec.get("strategy", selected_strategy), PARAM_META)
                for pk, pv in rec["params"].items():
                    meta = rec_meta.get(pk) or PARAM_META.get(pk) or CCI_PARAM_META.get(pk)
                    zh   = meta[4] if meta else pk
                    p_rows.append({"參數": zh, "數值": pv})
                st.dataframe(pd.DataFrame(p_rows), hide_index=True,
                             use_container_width=True)

            with col_right:
                new_name = st.text_input(
                    "重新命名此紀錄",
                    value=rec["label"],
                    key=f"rename_{uid}",
                )
                if st.button("✏️ 確認改名", key=f"btn_rename_{uid}"):
                    st.session_state.history[real_i]["label"] = new_name
                    save_history(st.session_state.history)
                    st.rerun()

                st.markdown("<br>", unsafe_allow_html=True)

                if st.button("🗑️ 刪除此紀錄", key=f"btn_del_{uid}",
                             type="secondary"):
                    st.session_state.history.pop(real_i)
                    save_history(st.session_state.history)
                    st.rerun()

                st.markdown("<br>", unsafe_allow_html=True)

                if st.button("📥 載入此參數", key=f"btn_load_{uid}"):
                    st.session_state.ctx_params[ctx_key]  = rec["params"]
                    st.session_state.ctx_metrics[ctx_key] = rec["metrics"]
                    st.rerun()
