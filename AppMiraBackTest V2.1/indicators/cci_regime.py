import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots


# ==========================================
# CCI Regime Oscillator
# Converted from Pine Script by @Felix_Hsu
# ==========================================

def _compute_cci(src: pd.Series, length: int) -> pd.Series:
    """Standard CCI calculation using typical price mean and mean deviation."""
    rolling_mean = src.rolling(length).mean()
    rolling_mad = src.rolling(length).apply(lambda x: np.mean(np.abs(x - np.mean(x))), raw=True)
    cci = (src - rolling_mean) / (0.015 * rolling_mad)
    return cci


def _percent_rank(series: pd.Series, length: int) -> pd.Series:
    """
    Replicates Pine Script ta.percentrank:
    Returns the percentage of values in the lookback window that are
    strictly less than the current value (0–100).
    """
    def prank(window):
        current = window[-1]
        return np.sum(window[:-1] < current) / (length - 1) * 100 if length > 1 else 50.0

    return series.rolling(length).apply(prank, raw=True)


def _auto_params(timeframe: str):
    """Map timeframe string to auto CCI/norm lengths and OB/OS levels."""
    tf_map_cci = {
        "1m": 10, "2m": 12, "3m": 13, "4m": 14, "5m": 14,
        "10m": 16, "15m": 20, "30m": 25, "45m": 28,
        "1h": 30, "2h": 34, "4h": 40, "1d": 40, "1w": 50
    }
    tf_map_norm = {
        "1m": 60, "2m": 70, "3m": 75, "4m": 80, "5m": 80,
        "10m": 90, "15m": 100, "30m": 100, "45m": 120,
        "1h": 120, "2h": 150, "4h": 200, "1d": 200, "1w": 200
    }
    tf_map_ob = {
        "1m": 55, "5m": 60, "15m": 60, "1h": 65, "4h": 70
    }

    cci_len = tf_map_cci.get(timeframe, 20)
    norm_len = tf_map_norm.get(timeframe, 100)
    ob = tf_map_ob.get(timeframe, 60)
    os_ = -ob
    return cci_len, norm_len, ob, os_


def compute_cci_regime(
    df: pd.DataFrame,
    timeframe: str = "1h",
    auto_param: bool = True,
    cci_len: int = 20,
    norm_len: int = 100,
    regime_thresh: int = 20,
    ob_level: int = 60,
    os_level: int = -60
) -> pd.DataFrame:
    """
    Compute CCI Regime Oscillator columns and add to a copy of df.

    Returns df with additional columns:
        cci_raw       – raw CCI
        cci           – normalized CCI (-100 to +100)
        is_bull       – bool
        is_bear       – bool
        is_neutral    – bool
        is_ob         – overbought zone
        is_os         – oversold zone
        extreme_long  – extreme oversold reversal signal
        extreme_short – extreme overbought reversal signal
        regime_color  – hex color string per bar
    """
    result = df.copy()

    # Auto params
    if auto_param:
        cci_len, norm_len, ob_level, os_level = _auto_params(timeframe)

    # Source: ohlc4
    src = (result["open"] + result["high"] + result["low"] + result["close"]) / 4

    # Raw CCI
    result["cci_raw"] = _compute_cci(src, cci_len)

    # Normalize via percentrank → rescale to -100..+100
    result["cci"] = (_percent_rank(result["cci_raw"], norm_len) - 50) * 2

    cci = result["cci"]

    # Regime
    result["is_bull"] = cci > regime_thresh
    result["is_bear"] = cci < -regime_thresh
    result["is_neutral"] = ~result["is_bull"] & ~result["is_bear"]

    # Extreme zones
    result["is_ob"] = cci >= ob_level
    result["is_os"] = cci <= os_level

    # Turning point detection
    cci_shifted1 = cci.shift(1)
    cci_shifted2 = cci.shift(2)

    turned_up   = (cci > cci_shifted1) & (cci_shifted1 <= cci_shifted2)
    turned_down = (cci < cci_shifted1) & (cci_shifted1 >= cci_shifted2)

    result["extreme_long"]  = result["is_os"] & turned_up
    result["extreme_short"] = result["is_ob"] & turned_down

    # Regime color
    def _color(row):
        if row["is_bull"]:
            return "#26a69a"
        elif row["is_bear"]:
            return "#ef5350"
        else:
            return "#9e9e9e"

    result["regime_color"] = result.apply(_color, axis=1)

    return result


def build_cci_regime_chart(
    df: pd.DataFrame,
    symbol: str,
    timeframe: str,
    auto_param: bool = True,
    cci_len: int = 20,
    norm_len: int = 100,
    regime_thresh: int = 20,
    ob_level: int = 60,
    os_level: int = -60
) -> go.Figure:
    """
    Build a two-panel Plotly chart:
      - Top panel  : Candlestick price chart
      - Bottom panel: CCI Regime Oscillator
    """
    data = compute_cci_regime(
        df, timeframe, auto_param,
        cci_len, norm_len, regime_thresh, ob_level, os_level
    )

    fig = make_subplots(
        rows=2, cols=1,
        shared_xaxes=True,
        row_heights=[0.6, 0.4],
        vertical_spacing=0.03,
        subplot_titles=[f"{symbol} ({timeframe}) — K線圖", "CCI Regime Oscillator"]
    )

    # ── Panel 1: Candlestick ──────────────────────────────────────────────
    fig.add_trace(
        go.Candlestick(
            x=data["timestamp"],
            open=data["open"],
            high=data["high"],
            low=data["low"],
            close=data["close"],
            name="K線",
            increasing_line_color="#26a69a",
            decreasing_line_color="#ef5350",
            showlegend=False
        ),
        row=1, col=1
    )

    # ── Panel 2: CCI Regime line (colored segments) ───────────────────────
    # Draw one segment per bar using individual scatter traces would be slow;
    # instead we split into 3 series by regime.
    x = data["timestamp"]
    cci = data["cci"]

    for regime, color, name in [
        ("is_bull",    "#26a69a", "Bull"),
        ("is_bear",    "#ef5350", "Bear"),
        ("is_neutral", "#9e9e9e", "Neutral"),
    ]:
        mask = data[regime]
        # Connect segments: replace non-matching bars with NaN so lines break
        y_seg = cci.where(mask, other=np.nan)
        fig.add_trace(
            go.Scatter(
                x=x, y=y_seg,
                mode="lines",
                line=dict(color=color, width=2),
                name=f"CCI {name}",
                showlegend=True,
                connectgaps=False
            ),
            row=2, col=1
        )

    # Overbought / Oversold shaded zones
    y_ob  = ob_level  if not auto_param else (_auto_params(timeframe)[2])
    y_os  = os_level  if not auto_param else (_auto_params(timeframe)[3])

    fig.add_hrect(y0=y_ob, y1=100,  fillcolor="rgba(239,83,80,0.08)",   line_width=0, row=2, col=1)
    fig.add_hrect(y0=-100, y1=y_os, fillcolor="rgba(38,166,154,0.08)",  line_width=0, row=2, col=1)

    # OB / OS dashed lines
    for level, color, dash in [
        (y_ob,  "#ef5350", "dash"),
        (y_os,  "#26a69a", "dash"),
        (0,     "#888888", "dot"),
        (100,   "rgba(150,150,150,0.3)", "solid"),
        (-100,  "rgba(150,150,150,0.3)", "solid"),
    ]:
        fig.add_hline(
            y=level, line_color=color, line_dash=dash,
            line_width=1, row=2, col=1
        )

    # Regime threshold dashed lines
    for level in [regime_thresh, -regime_thresh]:
        fig.add_hline(
            y=level, line_color="rgba(200,200,200,0.25)",
            line_dash="dot", line_width=1, row=2, col=1
        )

    # ── Extreme signals ───────────────────────────────────────────────────
    long_signals  = data[data["extreme_long"]]
    short_signals = data[data["extreme_short"]]

    if not long_signals.empty:
        fig.add_trace(
            go.Scatter(
                x=long_signals["timestamp"],
                y=long_signals["cci"],
                mode="markers",
                marker=dict(symbol="circle", color="#26a69a", size=8),
                name="Extreme Long",
                showlegend=True
            ),
            row=2, col=1
        )

    if not short_signals.empty:
        fig.add_trace(
            go.Scatter(
                x=short_signals["timestamp"],
                y=short_signals["cci"],
                mode="markers",
                marker=dict(symbol="circle", color="#ef5350", size=8),
                name="Extreme Short",
                showlegend=True
            ),
            row=2, col=1
        )

    # ── Layout ────────────────────────────────────────────────────────────
    fig.update_layout(
        title=f"CCI Regime Oscillator — {symbol} {timeframe}",
        template="plotly_dark",
        height=750,
        xaxis_rangeslider_visible=False,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        margin=dict(l=60, r=20, t=60, b=40),
        paper_bgcolor="#131722",
        plot_bgcolor="#131722",
    )

    fig.update_yaxes(
        gridcolor="rgba(255,255,255,0.05)",
        zerolinecolor="rgba(255,255,255,0.1)",
        row=2, col=1
    )
    fig.update_yaxes(
        gridcolor="rgba(255,255,255,0.05)",
        row=1, col=1
    )
    fig.update_xaxes(
        gridcolor="rgba(255,255,255,0.05)",
        showgrid=True
    )

    return fig
