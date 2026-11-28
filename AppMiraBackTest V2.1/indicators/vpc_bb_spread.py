import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots


# ==========================================
# VPC-BB 價差拒絕指標 (VPC-BB Spread Rejection Oscillator)
#
# 依據：使用者提供的研究報告（BTC Research Terminal，2026-08-02）
#       「VPC 中軌 vs BB 中軌」量能歸因研究，3.2 節核心發現：
#       過去 N 根漲幅 > 門檻、但當下 VPC 中樞 < BB 中軌（缺乏量能背書）
#       的上漲，後續容易被拒絕、回吐（報告資料：n=409，平均回吐54bp，勝率44%）。
#
# 只做空，不生造對稱多頭邏輯（報告本身沒有驗證對稱情境）。
# 報告未給精確公式的地方（vpc_mid 視窗長度、觸碰容忍度等）沿用來源檔案的假設，
# 已在下方參數註解標明。
# ==========================================

def compute_vpc_bb_spread(
    df: pd.DataFrame,
    vpc_period: int = 280,
    bb_period: int = 30,
    rally_lookback_bars: int = 6,
    rally_threshold_pct: float = 0.5,
) -> pd.DataFrame:
    """
    計算 VPC-BB 價差拒絕指標欄位。

    Parameters
    ----------
    vpc_period           : VPC 中樞（量加權價格中樞）滾動視窗長度（根數）
    bb_period             : BB 中軌 SMA 週期
    rally_lookback_bars   : 「過去 N 根漲幅」的 N（報告原文是 1h K棒的6根，非小時數）
    rally_threshold_pct   : 漲幅觸發門檻（%）

    Returns
    -------
    df 副本，新增欄位：
        vpc_mid          – 量加權價格中樞（vpc_period 根滾動 VWAP）
        bb_mid           – BB 中軌（bb_period 根 SMA 收盤價）
        spread           – vpc_mid - bb_mid
        spread_pct       – spread / bb_mid * 100
        is_backed        – bool，vpc_mid > bb_mid（有量能背書）
        rally_return_pct – 過去 rally_lookback_bars 根漲幅 %
        reject_setup     – bool，無背書上漲觸發點（做空訊號依據）
    """
    result = df.copy()

    close  = result["close"]
    volume = result["volume"]

    # VPC 中樞：滾動視窗量加權平均價
    pv = close * volume
    result["vpc_mid"] = pv.rolling(vpc_period).sum() / volume.rolling(vpc_period).sum()

    # BB 中軌：SMA 收盤價
    result["bb_mid"] = close.rolling(bb_period).mean()

    result["spread"]     = result["vpc_mid"] - result["bb_mid"]
    result["spread_pct"] = result["spread"] / result["bb_mid"] * 100

    valid = result["vpc_mid"].notna() & result["bb_mid"].notna()

    # is_backed = True 代表 vpc_mid > bb_mid（有追買量能背書）
    result["is_backed"] = result["spread"] > 0

    result["rally_return_pct"] = close.pct_change(periods=rally_lookback_bars) * 100

    # 核心發現：無背書上漲（過去 N 根漲幅 > 門檻 且 當下屬弱態）
    result["reject_setup"] = (
        (result["rally_return_pct"] > rally_threshold_pct)
        & (~result["is_backed"])
        & valid
    )

    return result


def simulate_vpc_bb_trades(
    df: pd.DataFrame,
    vpc_period: int = 280,
    bb_period: int = 30,
    rally_lookback_bars: int = 6,
    rally_threshold_pct: float = 0.5,
    stop_loss_pct: float = 1.0,
    take_profit_pct: float = 0.6,
    max_hold_bars: int = 24,
) -> pd.DataFrame:
    """
    模擬只做空交易（邏輯與 MiraBackTest.run_backtest_vpc() 一致），
    回傳每筆交易的進出場明細，供繪圖標註出場位置使用。

    出場（三選一，先到先出）：
      停損：high 觸及 進場價 × (1 + stop_loss_pct/100)
      停利：low  觸及 進場價 × (1 - take_profit_pct/100)
      時間：持倉滿 max_hold_bars 根，以收盤價出場

    Returns
    -------
    DataFrame，每列一筆交易：
        entry_idx, entry_time, entry_px,
        exit_idx, exit_time, exit_px,
        exit_type  — "stop_loss" | "take_profit" | "time"
        sl_px, tp_px   — 本筆交易的停損/停利價位（持倉期間固定）
        pnl_pct, bars
    """
    data = compute_vpc_bb_spread(
        df, vpc_period, bb_period, rally_lookback_bars, rally_threshold_pct
    ).reset_index(drop=True)

    trades   = []
    position = False
    entry_px = entry_idx = 0
    sl_px = tp_px = 0.0

    for i in range(1, len(data)):
        row = data.iloc[i]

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
                    exit_px, exit_type = sl_px, "stop_loss"
                elif hit_tp:
                    exit_px, exit_type = tp_px, "take_profit"
                else:
                    exit_px, exit_type = row["close"], "time"

                pnl = (entry_px - exit_px) / entry_px * 100
                trades.append({
                    "entry_idx":  entry_idx,
                    "entry_time": data["timestamp"].iloc[entry_idx],
                    "entry_px":   entry_px,
                    "exit_idx":   i,
                    "exit_time":  row["timestamp"],
                    "exit_px":    exit_px,
                    "exit_type":  exit_type,
                    "sl_px":      sl_px,
                    "tp_px":      tp_px,
                    "pnl_pct":    round(pnl, 4),
                    "bars":       i - entry_idx,
                })
                position = False

    cols = ["entry_idx", "entry_time", "entry_px", "exit_idx", "exit_time",
            "exit_px", "exit_type", "sl_px", "tp_px", "pnl_pct", "bars"]
    return pd.DataFrame(trades, columns=cols)


def build_vpc_bb_exit_chart(
    df: pd.DataFrame,
    symbol: str,
    timeframe: str,
    vpc_period: int = 280,
    bb_period: int = 30,
    rally_lookback_bars: int = 6,
    rally_threshold_pct: float = 0.5,
    stop_loss_pct: float = 1.0,
    take_profit_pct: float = 0.6,
    max_hold_bars: int = 24,
) -> go.Figure:
    """
    第二張K棒圖：標出每筆模擬空單的進場、停損出場、停利出場、時間出場位置，
    並用虛線畫出持倉期間的停損/停利價位帶。

    標記說明：
      紅色倒三角   = 空單進場
      橘色 X       = 停損出場
      綠色正三角   = 停利出場
      灰色圓點     = 持滿 max_hold_bars 根、以收盤價時間出場
      紅色虛線     = 該筆持倉期間的停損價位
      綠色虛線     = 該筆持倉期間的停利價位
    """
    data = compute_vpc_bb_spread(
        df, vpc_period, bb_period, rally_lookback_bars, rally_threshold_pct
    )
    trades = simulate_vpc_bb_trades(
        df, vpc_period, bb_period, rally_lookback_bars, rally_threshold_pct,
        stop_loss_pct, take_profit_pct, max_hold_bars,
    )

    fig = go.Figure()
    fig.add_trace(go.Candlestick(
        x=data["timestamp"], open=data["open"], high=data["high"],
        low=data["low"], close=data["close"], name="K線",
        increasing_line_color="#26a69a", decreasing_line_color="#ef5350",
        showlegend=False,
    ))
    fig.add_trace(go.Scatter(x=data["timestamp"], y=data["vpc_mid"], mode="lines",
                              name="VPC 中樞", line=dict(width=1, color="#ffa726")))
    fig.add_trace(go.Scatter(x=data["timestamp"], y=data["bb_mid"], mode="lines",
                              name="BB 中軌", line=dict(width=1, color="#42a5f5")))

    if not trades.empty:
        # ── 持倉期間停損/停利價位帶（每筆交易畫一條短虛線）──
        for is_first, (_, t) in enumerate(trades.iterrows(), start=0):
            show_leg = (is_first == 0)
            fig.add_trace(go.Scatter(
                x=[t["entry_time"], t["exit_time"]], y=[t["sl_px"], t["sl_px"]],
                mode="lines", line=dict(color="#ff8a65", width=1, dash="dot"),
                name="停損價位帶", legendgroup="sl", showlegend=show_leg,
                hoverinfo="skip",
            ))
            fig.add_trace(go.Scatter(
                x=[t["entry_time"], t["exit_time"]], y=[t["tp_px"], t["tp_px"]],
                mode="lines", line=dict(color="#69f0ae", width=1, dash="dot"),
                name="停利價位帶", legendgroup="tp", showlegend=show_leg,
                hoverinfo="skip",
            ))

        entries    = trades
        sl_exits   = trades[trades["exit_type"] == "stop_loss"]
        tp_exits   = trades[trades["exit_type"] == "take_profit"]
        time_exits = trades[trades["exit_type"] == "time"]

        fig.add_trace(go.Scatter(
            x=entries["entry_time"], y=entries["entry_px"] * 1.002, mode="markers",
            name="空單進場", marker=dict(symbol="triangle-down", size=10, color="#ff1744"),
        ))
        if not sl_exits.empty:
            fig.add_trace(go.Scatter(
                x=sl_exits["exit_time"], y=sl_exits["exit_px"], mode="markers",
                name="停損出場", marker=dict(symbol="x", size=10, color="#ff9100"),
            ))
        if not tp_exits.empty:
            fig.add_trace(go.Scatter(
                x=tp_exits["exit_time"], y=tp_exits["exit_px"], mode="markers",
                name="停利出場", marker=dict(symbol="triangle-up", size=10, color="#00e676"),
            ))
        if not time_exits.empty:
            fig.add_trace(go.Scatter(
                x=time_exits["exit_time"], y=time_exits["exit_px"], mode="markers",
                name="時間出場", marker=dict(symbol="circle", size=8, color="#9e9e9e"),
            ))

    fig.update_layout(
        title=f"VPC-BB 價差拒絕指標 — 進出場位置圖 — {symbol} {timeframe}",
        template="plotly_dark",
        height=650,
        xaxis_rangeslider_visible=False,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        margin=dict(l=60, r=20, t=60, b=40),
        paper_bgcolor="#131722",
        plot_bgcolor="#131722",
        font=dict(color="#ffffff"),
    )
    fig.update_yaxes(gridcolor="rgba(255,255,255,0.05)")
    fig.update_xaxes(gridcolor="rgba(255,255,255,0.05)", showgrid=True)

    return fig


def build_vpc_bb_spread_chart(
    df: pd.DataFrame,
    symbol: str,
    timeframe: str,
    vpc_period: int = 280,
    bb_period: int = 30,
    rally_lookback_bars: int = 6,
    rally_threshold_pct: float = 0.5,
) -> go.Figure:
    """
    Build a two-panel Plotly chart:
      - Top panel   : Candlestick + vpc_mid / bb_mid 疊圖，
                      reject_setup 觸發點以紅色倒三角標註（做空訊號位置）
      - Bottom panel: VPC−BB 價差百分比（spread_pct）
    """
    data = compute_vpc_bb_spread(
        df, vpc_period, bb_period, rally_lookback_bars, rally_threshold_pct
    )

    fig = make_subplots(
        rows=2, cols=1,
        shared_xaxes=True,
        row_heights=[0.65, 0.35],
        vertical_spacing=0.03,
        subplot_titles=[f"{symbol} ({timeframe}) — K線圖 + VPC/BB 中樞",
                         "VPC−BB 價差 (%)"]
    )

    # ── Panel 1: Candlestick + vpc_mid / bb_mid ─────────────────────────
    fig.add_trace(
        go.Candlestick(
            x=data["timestamp"], open=data["open"], high=data["high"],
            low=data["low"], close=data["close"], name="K線",
            increasing_line_color="#26a69a", decreasing_line_color="#ef5350",
            showlegend=False
        ),
        row=1, col=1
    )
    fig.add_trace(
        go.Scatter(x=data["timestamp"], y=data["vpc_mid"], mode="lines",
                    name="VPC 中樞", line=dict(width=1.3, color="#ffa726")),
        row=1, col=1
    )
    fig.add_trace(
        go.Scatter(x=data["timestamp"], y=data["bb_mid"], mode="lines",
                    name="BB 中軌", line=dict(width=1.3, color="#42a5f5")),
        row=1, col=1
    )

    setups = data[data["reject_setup"] == True]  # noqa: E712
    if not setups.empty:
        fig.add_trace(
            go.Scatter(
                x=setups["timestamp"], y=setups["high"] * 1.002, mode="markers",
                name="無背書上漲（做空訊號）",
                marker=dict(symbol="triangle-down", size=10, color="#ff1744"),
            ),
            row=1, col=1
        )

    # ── Panel 2: spread_pct ──────────────────────────────────────────────
    fig.add_trace(
        go.Scatter(x=data["timestamp"], y=data["spread_pct"], mode="lines",
                    name="VPC−BB 價差 %", line=dict(width=1.5, color="#ab47bc")),
        row=2, col=1
    )
    fig.add_hline(y=0, line_color="#888888", line_dash="dot", line_width=1, row=2, col=1)

    # ── Layout ────────────────────────────────────────────────────────────
    fig.update_layout(
        title=f"VPC-BB 價差拒絕指標 — {symbol} {timeframe}",
        template="plotly_dark",
        height=750,
        xaxis_rangeslider_visible=False,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        margin=dict(l=60, r=20, t=60, b=40),
        paper_bgcolor="#131722",
        plot_bgcolor="#131722",
        font=dict(color="#ffffff"),
    )
    fig.update_annotations(font_color="#ffffff")  # 修正子圖標題（subplot_titles）文字顏色
    fig.update_yaxes(gridcolor="rgba(255,255,255,0.05)", row=1, col=1)
    fig.update_yaxes(
        gridcolor="rgba(255,255,255,0.05)",
        zerolinecolor="rgba(255,255,255,0.1)",
        row=2, col=1
    )
    fig.update_xaxes(gridcolor="rgba(255,255,255,0.05)", showgrid=True)

    return fig
