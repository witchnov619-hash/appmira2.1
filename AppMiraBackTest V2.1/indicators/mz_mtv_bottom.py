import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots


# ============================================================
# 輔助函式
# ============================================================

def _swma(series: np.ndarray) -> np.ndarray:
    """
    Symmetrically Weighted Moving Average (SWMA) - 4 期
    TradingView Pine Script 權重：[1/6, 2/6, 2/6, 1/6]
    """
    w = np.array([1 / 6, 2 / 6, 2 / 6, 1 / 6])
    out = np.full(len(series), np.nan)
    for i in range(3, len(series)):
        out[i] = np.dot(series[i - 3: i + 1], w)
    return out


def _atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, length: int) -> np.ndarray:
    """
    True Range → Wilder's RMA（與 TradingView atr() 相同）
    """
    tr = np.maximum(high[1:] - low[1:],
          np.maximum(np.abs(high[1:] - close[:-1]),
                     np.abs(low[1:]  - close[:-1])))
    tr = np.concatenate([[np.nan], tr])

    atr_vals = np.full(len(tr), np.nan)
    # 找第一個有效的起始點
    start = length - 1
    while start < len(tr) and np.isnan(tr[start]):
        start += 1
    if start >= len(tr):
        return atr_vals

    # 初始 SMA 作為種子
    seed_slice = tr[max(0, start - length + 1): start + 1]
    valid_seed = seed_slice[~np.isnan(seed_slice)]
    if len(valid_seed) == 0:
        return atr_vals
    atr_vals[start] = np.mean(valid_seed)

    alpha = 1 / length
    for i in range(start + 1, len(tr)):
        if np.isnan(tr[i]):
            atr_vals[i] = atr_vals[i - 1]
        else:
            atr_vals[i] = atr_vals[i - 1] * (1 - alpha) + tr[i] * alpha
    return atr_vals


def _compute_ama(close: np.ndarray,
                 length: int,
                 maj_length: int,
                 min_length: int) -> np.ndarray:
    """
    Adaptive Moving Average (AMA) - 對齊 Pine Script 邏輯
    final = mult * (minAlpha - majAlpha) + majAlpha
    ma[i] = ma[i-1] + pow(final, 2) * (src - ma[i-1])
    """
    n         = len(close)
    min_alpha = 2 / (min_length + 1)
    maj_alpha = 2 / (maj_length + 1)

    ma = np.full(n, np.nan)

    for i in range(n):
        # highest / lowest of (length+1) bars ending at i
        lo_idx = max(0, i - length)       # Pine highest/lowest 用 length+1 個 bar
        window_h = close[lo_idx: i + 1]
        window_l = close[lo_idx: i + 1]
        hh = np.max(window_h)
        ll = np.min(window_l)

        if hh - ll != 0:
            mult = abs(2 * close[i] - ll - hh) / (hh - ll)
        else:
            mult = 0.0

        final = mult * (min_alpha - maj_alpha) + maj_alpha
        alpha = final ** 2

        if i == 0 or np.isnan(ma[i - 1]):
            ma[i] = close[i]
        else:
            ma[i] = ma[i - 1] + alpha * (close[i] - ma[i - 1])

    return ma


# ============================================================
# 主函式
# ============================================================

def build_mz_mtv_bottom_chart(
    df: pd.DataFrame,
    symbol: str,
    timeframe: str,
    # AMA 參數
    ama_length: int   = 365,
    maj_length: int   = 100,
    min_length: int   = 50,
    # Envelope 參數
    show_env: bool    = True,
    atr_mult: float   = 20.0,
    env_atr: int      = 40,
    use_swma: bool    = True,
    # Fibonacci 乘數
    m1: float = 0.236,
    m2: float = 0.382,
    m3: float = 0.500,
    m4: float = 0.618,
    m5: float = 0.764,
    m6: float = 1.000,
) -> go.Figure:
    """
    MZ MTV Bottom 指標 - 由 Pine Script "MZ BTC Bottom" 移植而來
    ─────────────────────────────────────────────────────────────
    核心組成：
      1. Adaptive MA (AMA) 綠色底部線
      2. ATR × Fibonacci 乘數的 6 條 Envelope 帶
      3. p1↔AMA 紅色填充（超賣底部區）
      4. p5↔p6 藍色填充（頂部壓力區）
    """
    df = df.copy()
    df['timestamp'] = pd.to_datetime(df['timestamp'])

    close  = df['close'].values
    high   = df['high'].values
    low    = df['low'].values
    times  = df['timestamp'].tolist()

    # ── 計算核心指標 ──────────────────────────────────────
    ma      = _compute_ama(close, ama_length, maj_length, min_length)
    atr_val = _atr(high, low, close, env_atr)
    dev     = atr_mult * atr_val

    fibs = [m1, m2, m3, m4, m5, m6]
    bands = []
    for m in fibs:
        raw = ma + m * dev
        band = _swma(raw) if use_swma else raw
        bands.append(band)

    upper_1, upper_2, upper_3, upper_4, upper_5, upper_6 = bands

    # ── 建立圖表 ──────────────────────────────────────────
    fig = go.Figure()

    # [1] 基礎 K 線
    fig.add_trace(go.Candlestick(
        x=df['timestamp'],
        open=df['open'], high=df['high'],
        low=df['low'],   close=df['close'],
        name='K線',
        increasing_line_color='#089981',
        decreasing_line_color='#F23645',
        increasing_fillcolor='#089981',
        decreasing_fillcolor='#F23645',
    ))

    # ── Envelope 帶 ───────────────────────────────────────
    band_cfg = [
        # (data,       name,        color_hex,  width, opacity)
        (upper_1, "Fib 0.236", "#ef5350",   1,  0.55),
        (upper_2, "Fib 0.382", "#ef5350",   1,  0.55),
        (upper_3, "Fib 0.500", "#26a69a",   3,  0.55),
        (upper_4, "Fib 0.618", "#2196F3",   1,  0.55),
        (upper_5, "Fib 0.764", "#2196F3",   1,  0.55),
        (upper_6, "Fib 1.000", "#2196F3",   2,  0.55),
    ]

    plotted_bands = {}
    if show_env:
        for band_data, band_name, hex_color, lw, opacity in band_cfg:
            # 過濾 NaN
            valid_mask = ~np.isnan(band_data)
            x_plot = [t for t, v in zip(times, valid_mask) if v]
            y_plot = band_data[valid_mask]

            trace = go.Scatter(
                x=x_plot,
                y=y_plot,
                mode='lines',
                name=band_name,
                line=dict(color=_hex_with_alpha(hex_color, opacity), width=lw),
                hovertemplate=f'{band_name}: %{{y:,.2f}}<extra></extra>'
            )
            fig.add_trace(trace)
            plotted_bands[band_name] = trace

    # [2] AMA 主線（最後繪製，確保在最上層）
    valid_ma = ~np.isnan(ma)
    fig.add_trace(go.Scatter(
        x=[t for t, v in zip(times, valid_ma) if v],
        y=ma[valid_ma],
        mode='lines',
        name='MZ AMA (底部線)',
        line=dict(color='#00e676', width=4),
        hovertemplate='AMA: %{y:,.2f}<extra></extra>'
    ))

    # ── Fill 區域 ─────────────────────────────────────────
    # fill(p1, ama_plot)：Fib 0.236 ↔ AMA → 淡紅（超賣底部區）
    # fill(p5, p6)      ：Fib 0.764 ↔ Fib 1.000 → 淡藍（頂部壓力區）
    if show_env:
        _add_fill_band(fig, times, upper_1, ma,      'rgba(239,83,80,0.10)',   'Fill: AMA↔0.236')
        _add_fill_band(fig, times, upper_5, upper_6, 'rgba(33,150,243,0.12)',  'Fill: 0.764↔1.000')

    # ── 版面設定 ──────────────────────────────────────────
    y_min = np.nanmin(ma) * 0.95
    y_max = np.nanmax(upper_6[~np.isnan(upper_6)]) * 1.05 if show_env else np.nanmax(close) * 1.05

    fig.update_layout(
        title=f"{symbol} | {timeframe} | MZ MTV Bottom (Adaptive MA + Fib Envelope)",
        yaxis_title='價格 (USDT)',
        xaxis_rangeslider_visible=False,
        template='plotly_dark',
        hovermode='x unified',
        legend=dict(
            yanchor='top', y=0.99,
            xanchor='left', x=0.01,
            font=dict(size=11)
        ),
        margin=dict(l=50, r=50, t=55, b=50),
        xaxis=dict(type='date'),
        yaxis=dict(range=[y_min, y_max])
    )

    return fig


# ============================================================
# 內部輔助
# ============================================================

def _hex_with_alpha(hex_color: str, alpha: float) -> str:
    """將 #rrggbb 轉成 rgba(r,g,b,alpha)"""
    h = hex_color.lstrip('#')
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f'rgba({r},{g},{b},{alpha})'


def _add_fill_band(fig, times, upper: np.ndarray, lower: np.ndarray,
                   fill_color: str, name: str):
    """用 tonexty 填充兩條線之間的區域"""
    # 找共同有效索引
    valid = ~(np.isnan(upper) | np.isnan(lower))
    x_v  = [t for t, v in zip(times, valid) if v]
    y_up = upper[valid]
    y_lo = lower[valid]

    if len(x_v) == 0:
        return

    # 上邊界
    fig.add_trace(go.Scatter(
        x=x_v, y=y_up,
        mode='lines', line=dict(width=0),
        showlegend=False, hoverinfo='skip',
        name=f'_{name}_top'
    ))
    # 下邊界（填充到上邊界）
    fig.add_trace(go.Scatter(
        x=x_v, y=y_lo,
        mode='lines', line=dict(width=0),
        fill='tonexty',
        fillcolor=fill_color,
        showlegend=True,
        name=name,
        hoverinfo='skip'
    ))
