import streamlit as st
import plotly.graph_objects as go
import pandas as pd
import json
import os
from datetime import datetime, timedelta
from data_fetcher import DataFetcher

# ==========================================
# 1. 引入所有指標模組 (appCCI)
# ==========================================

from indicators.vegas_200_bv import build_vegas_200_bv_chart
from indicators.fbp_oscillator import build_fbp_chart
from indicators.cci_regime import build_cci_regime_chart

from indicators.mz_mtv_bottom import build_mz_mtv_bottom_chart

# ==========================================
# 1b. 引入所有指標模組 (app)
# ==========================================
from indicators.rsi_cross_70 import build_rsi_cross_70_chart

from indicators.ema_pullback_daily import build_ema_pullback_daily_chart

from indicators.btc_mean_reversion import build_btc_mean_reversion_chart


# ==========================================
# 2. 記憶體檔案設定與輔助函式 (JSON 儲存)
# ==========================================
DATA_FILE = "manual_walls.json"

WALL_TYPES = {
    "高強度爆倉清算牆 (黃色)": "rgba(255, 255, 0, 0.8)",
    "低強度爆倉清算牆 (黃綠色)": "rgba(173, 255, 47, 0.8)",
    "高強度掛單牆 (紫色)": "rgba(186, 85, 211, 0.8)"
}

def load_walls():
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                walls = json.load(f)
                for w in walls:
                    w['start'] = datetime.fromisoformat(w['start'])
                    if w['end'] != "ongoing":
                        w['end'] = datetime.fromisoformat(w['end'])
                    if 'color' not in w:
                        w['color'] = WALL_TYPES["高強度爆倉清算牆 (黃色)"]
                        w['type_name'] = "高強度爆倉清算牆 (黃色)"
                return walls
        except Exception as e:
            st.error(f"讀取存檔失敗，已重置清單。錯誤: {e}")
            return []
    return []

def save_walls(walls):
    serializable_walls = []
    for w in walls:
        sw = w.copy()
        sw['start'] = sw['start'].isoformat()
        if sw['end'] != "ongoing":
            sw['end'] = sw['end'].isoformat()
        serializable_walls.append(sw)
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(serializable_walls, f, ensure_ascii=False, indent=4)

# ==========================================
# 3. 頁面與狀態初始化
# ==========================================
st.set_page_config(page_title="綜合加密貨幣技術分析系統", layout="wide")
st.title("🚀 綜合加密貨幣技術分析 & 清算牆系統")

if "manual_walls" not in st.session_state:
    st.session_state.manual_walls = load_walls()

# ==========================================
# 4. 側邊欄：基礎設定
# ==========================================
st.sidebar.header("📊 基礎設定面板")

symbol = st.sidebar.selectbox(
    "選擇幣種",
    ["BTC/USDT", "ETH/USDT", "BNB/USDT", "SOL/USDT", "OKB/USDT", "DOGE/USDT"]
)

timeframe = st.sidebar.selectbox(
    "選擇時間週期",
    ["15m", "1h", "4h", "1d", "1w"]
)

# ── 策略分組清單 ────────────────────────────────────────────────────────────
strategy_list = [
    # ── 群組 A：經典指標 ──
    "Vegas+200+Big Vol by RSU 指標",
    "FBP 假突破壓力震盪指標",
    "CCI Regime Oscillator 指標",
    "MZ MTV Bottom 指標",

    # ── 群組 B：量化趨勢策略 ──
    "─── 量化趨勢策略 ───",
    "RSI 強勢突破策略 (RSI > 70)",
    "EMA Pullback Daily (日周線趨勢回調引擎)",
    "BTC Mean Reversion (RSI 20/65 修復版)",

    # ── 佔位 ──
    "─── 其他策略 (待開發) ───",
]

selected_strategy = st.sidebar.selectbox("選擇技術指標", strategy_list)

# ==========================================
# 5. 各策略專屬參數面板
# ==========================================

# ── CCI Regime 參數面板 ────────────────────────────────────────────────────
if selected_strategy == "CCI Regime Oscillator 指標":
    st.sidebar.divider()
    st.sidebar.markdown("### ⚙️ CCI Regime 參數")
    auto_param = st.sidebar.checkbox("自動參數 (依時間週期)", value=True)
    if not auto_param:
        cci_len       = st.sidebar.slider("CCI 長度",              min_value=2,   max_value=100, value=20)
        norm_len      = st.sidebar.slider("Normalization Lookback", min_value=20,  max_value=300, value=100)
        regime_thresh = st.sidebar.slider("Regime Threshold (±)",   min_value=5,   max_value=40,  value=20)
        ob_level      = st.sidebar.slider("極端超買位",              min_value=50,  max_value=90,  value=60)
        os_level      = st.sidebar.slider("極端超賣位",              min_value=-90, max_value=-50, value=-60)
    else:
        cci_len, norm_len, regime_thresh, ob_level, os_level = 20, 100, 20, 60, -60

# ── MZ MTV Bottom 參數面板 ────────────────────────────────────────────────
if selected_strategy == "MZ MTV Bottom 指標":
    st.sidebar.divider()
    st.sidebar.markdown("### ⚙️ MZ MTV Bottom 參數")
    st.sidebar.markdown("**📐 Adaptive MA 設定**")
    mz_ama_length = st.sidebar.slider("AMA 長度",    min_value=50,  max_value=500, value=365, step=5)
    mz_maj_length = st.sidebar.slider("Major 長度",  min_value=10,  max_value=200, value=100)
    mz_min_length = st.sidebar.slider("Minor 長度",  min_value=5,   max_value=100, value=50)
    st.sidebar.markdown("**📏 Envelope (ATR 包絡帶) 設定**")
    mz_show_env   = st.sidebar.checkbox("顯示 Envelope 帶", value=True)
    mz_atr_mult   = st.sidebar.slider("ATR 距離乘數",  min_value=1.0,  max_value=50.0, value=20.0, step=0.5)
    mz_env_atr    = st.sidebar.slider("ATR 計算長度",  min_value=5,    max_value=100,  value=40)
    mz_use_swma   = st.sidebar.checkbox("套用 SWMA 平滑 Envelope", value=True)
    st.sidebar.markdown("**🔢 Fibonacci 乘數**")
    col_f1, col_f2 = st.sidebar.columns(2)
    mz_m1 = col_f1.number_input("Fib 1", value=0.236, step=0.01, format="%.3f")
    mz_m2 = col_f1.number_input("Fib 2", value=0.382, step=0.01, format="%.3f")
    mz_m3 = col_f1.number_input("Fib 3", value=0.500, step=0.01, format="%.3f")
    mz_m4 = col_f2.number_input("Fib 4", value=0.618, step=0.01, format="%.3f")
    mz_m5 = col_f2.number_input("Fib 5", value=0.764, step=0.01, format="%.3f")
    mz_m6 = col_f2.number_input("Fib 6", value=1.000, step=0.01, format="%.3f")

st.sidebar.divider()

# ==========================================
# 6. 側邊欄：手動輸入清算牆
# ==========================================
st.sidebar.markdown("### ✍️ 手動新增標記牆")

selected_wall_type = st.sidebar.selectbox("牆壁種類與強度", list(WALL_TYPES.keys()))
wall_price = st.sidebar.number_input("設定價格 (USDT)", value=70000.0, step=100.0)

is_ongoing = st.sidebar.checkbox("✅ 持續至最新時間 (不斷延伸)", value=True)

col1, col2 = st.sidebar.columns(2)
start_date = col1.date_input("開始日期", value=datetime.today() - timedelta(days=1))
start_time = col1.time_input("開始時間", value=datetime.strptime("00:00", "%H:%M").time())

if not is_ongoing:
    end_date = col2.date_input("結束日期", value=datetime.today())
    end_time = col2.time_input("結束時間", value=datetime.now().time())
else:
    col2.markdown("<br><span style='color:gray'>結束時間：持續中...</span>", unsafe_allow_html=True)

if st.sidebar.button("➕ 確定新增標記牆", use_container_width=True):
    start_dt = datetime.combine(start_date, start_time)
    end_dt   = "ongoing" if is_ongoing else datetime.combine(end_date, end_time)
    st.session_state.manual_walls.append({
        "symbol":    symbol,
        "tf":        timeframe,
        "type_name": selected_wall_type,
        "color":     WALL_TYPES[selected_wall_type],
        "price":     wall_price,
        "start":     start_dt,
        "end":       end_dt
    })
    save_walls(st.session_state.manual_walls)
    st.rerun()

# ── 標記管理 ──────────────────────────────────────────────────────────────
current_symbol_walls = [w for w in st.session_state.manual_walls if w.get("symbol") == symbol]
current_tf_walls     = [w for w in current_symbol_walls if w.get("tf") == timeframe]

if len(current_symbol_walls) > 0:
    st.sidebar.success(f"目前 {symbol} 共有 {len(current_symbol_walls)} 條標記\n(本級別 {timeframe} 有 {len(current_tf_walls)} 條)")

    if st.sidebar.button("↩️ 撤銷最新標記", use_container_width=True):
        for i in range(len(st.session_state.manual_walls) - 1, -1, -1):
            if st.session_state.manual_walls[i].get("symbol") == symbol:
                st.session_state.manual_walls.pop(i)
                break
        save_walls(st.session_state.manual_walls)
        st.rerun()

    if len(current_tf_walls) > 0:
        if st.sidebar.button(f"🧹 清除本時間標記 ({timeframe})", use_container_width=True):
            st.session_state.manual_walls = [
                w for w in st.session_state.manual_walls
                if not (w.get("symbol") == symbol and w.get("tf") == timeframe)
            ]
            save_walls(st.session_state.manual_walls)
            st.rerun()

    if st.sidebar.button("🗑️ 清除所有標記", use_container_width=True):
        st.session_state.manual_walls = [w for w in st.session_state.manual_walls if w.get("symbol") != symbol]
        save_walls(st.session_state.manual_walls)
        st.rerun()

# ==========================================
# 7. 獲取資料與生成圖表
# ==========================================
# 分隔線策略名稱（不可執行）
DIVIDER_ITEMS = {"─── 量化趨勢策略 ───", "─── 其他策略 (待開發) ───"}

if selected_strategy in DIVIDER_ITEMS:
    st.info("⬅️ 請從側邊欄選擇一個具體的技術指標策略。")
    st.stop()

with st.spinner(f'正在獲取 {symbol} 數據並計算 {selected_strategy}...'):
    fetcher = DataFetcher(limit=1000)
    df = fetcher.fetch_ohlcv(symbol, timeframe)

    if not df.empty:
        df['timestamp'] = pd.to_datetime(df['timestamp'])
        end_time_k = df['timestamp'].max()

        fig = None

        # ── 群組 A：經典指標 ──────────────────────────────────────────────
        if selected_strategy == "Vegas+200+Big Vol by RSU 指標":
            fig = build_vegas_200_bv_chart(df, symbol, timeframe)

        elif selected_strategy == "FBP 假突破壓力震盪指標":
            fig = build_fbp_chart(df, symbol, timeframe)

        elif selected_strategy == "CCI Regime Oscillator 指標":
            fig = build_cci_regime_chart(
                df, symbol, timeframe,
                auto_param=auto_param,
                cci_len=cci_len,
                norm_len=norm_len,
                regime_thresh=regime_thresh,
                ob_level=ob_level,
                os_level=os_level
            )

        elif selected_strategy == "MZ MTV Bottom 指標":
            fig = build_mz_mtv_bottom_chart(
                df, symbol, timeframe,
                ama_length=mz_ama_length,
                maj_length=mz_maj_length,
                min_length=mz_min_length,
                show_env=mz_show_env,
                atr_mult=mz_atr_mult,
                env_atr=mz_env_atr,
                use_swma=mz_use_swma,
                m1=mz_m1, m2=mz_m2, m3=mz_m3,
                m4=mz_m4, m5=mz_m5, m6=mz_m6,
            )

        # ── 群組 B：量化趨勢策略 ────────────────────────────────────────
        elif selected_strategy == "RSI 強勢突破策略 (RSI > 70)":
            fig = build_rsi_cross_70_chart(df, symbol, timeframe, rsi_length=14, rsi_level=70)

        elif selected_strategy == "EMA Pullback Daily (日線趨勢回調引擎)":
            if timeframe != "1d":
                st.error("🚨 警告：此策略專為『日線 (1d)』週期設計。當前週期將導致止損過於頻繁，失去量化優勢。")
            fig = build_ema_pullback_daily_chart(df, symbol, timeframe)

        elif selected_strategy == "BTC Mean Reversion (RSI 20/65 修復版)":
            fig = build_btc_mean_reversion_chart(df, symbol, timeframe)

        # ==========================================
        # 8. 疊加清算牆
        # ==========================================
        if fig:
            active_walls_for_table = []

            for wall in st.session_state.manual_walls:
                if wall.get("symbol") != symbol:
                    continue
                wall_tf = wall.get("tf", "1d")
                if wall_tf == timeframe:
                    active_walls_for_table.append(wall)
                    render_end_time = end_time_k if wall["end"] == "ongoing" else wall["end"]
                    wall_color  = wall.get("color", "rgba(255, 255, 0, 0.8)")
                    short_name  = wall.get("type_name", "清算牆").split(" ")[0]

                    try:
                        fig.add_trace(go.Scatter(
                            x=[wall["start"], render_end_time],
                            y=[wall["price"],  wall["price"]],
                            mode="lines",
                            line=dict(color=wall_color, width=4),
                            name=f"{short_name} {wall['price']}",
                            showlegend=True
                        ), row=1, col=1)
                    except Exception:
                        fig.add_trace(go.Scatter(
                            x=[wall["start"], render_end_time],
                            y=[wall["price"],  wall["price"]],
                            mode="lines",
                            line=dict(color=wall_color, width=4),
                            name=f"{short_name} {wall['price']}",
                            showlegend=True
                        ))

            # Y 軸防壓縮
            k_max     = df['high'].max()
            k_min     = df['low'].min()
            y_padding = (k_max - k_min) * 0.1
            try:
                fig.update_yaxes(range=[k_min - y_padding, k_max + y_padding], row=1, col=1)
            except Exception:
                fig.update_yaxes(range=[k_min - y_padding, k_max + y_padding])

            st.plotly_chart(fig, use_container_width=True)

            # ==========================================
            # 9. 牆壁明細表格
            # ==========================================
            if len(active_walls_for_table) > 0:
                st.markdown(f"### 📋 {symbol} 當前顯示的標記牆明細 ({timeframe})")
                df_walls = pd.DataFrame(active_walls_for_table)
                df_walls['start'] = pd.to_datetime(df_walls['start']).dt.strftime('%Y-%m-%d %H:%M')
                df_walls['end'] = df_walls['end'].apply(
                    lambda x: "🟢 持續中..." if x == "ongoing"
                    else pd.to_datetime(x).strftime('%Y-%m-%d %H:%M')
                )
                if 'type_name' not in df_walls.columns:
                    df_walls['type_name'] = "高強度爆倉清算牆 (黃色)"
                df_display = df_walls[['type_name', 'price', 'start', 'end']].copy()
                df_display.columns = ['種類', '標記價格', '起始時間', '結束時間']
                st.dataframe(df_display, width="stretch")

        else:
            st.warning("此指標圖表生成失敗。請檢查模組檔案是否正確放入 indicators 資料夾中。")

    else:
        st.error("無法獲取市場資料，請檢查網路狀態或 Binance API 連線。")
