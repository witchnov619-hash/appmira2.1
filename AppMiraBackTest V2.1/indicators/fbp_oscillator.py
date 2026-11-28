import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# ============================================================
# False Breakout Pressure (FBP) 假突破壓力震盪指標
# ============================================================
# 設計邏輯：
#
# 1. 相對強度軸 (Relative Strength Core)
#    - 計算 RSI(14) 作為基礎強度軸，代表市場當前動能方向
#
# 2. 假突破偵測 (False Breakout Detection)
#    每根 K 線判斷是否出現「假突破」：
#
#    多頭假突破 (Bull Fake)：
#      - K 棒低點刺破前 N 根低點 (向下假突破)
#      - 但收盤卻回到前低之上
#      → 代表空方嘗試破位但失敗，後續容易反彈
#
#    空頭假突破 (Bear Fake)：
#      - K 棒高點刺破前 N 根高點 (向上假突破)
#      - 但收盤卻回到前高之下
#      → 代表多方嘗試突破但失敗，後續容易下跌
#
# 3. FBP 指標合成
#    FBP = RSI 作為震盪底座
#    每次偵測到 Bear Fake → FBP 上升 (壓力累積)
#    每次偵測到 Bull Fake → FBP 下降 (壓力釋放)
#    壓力透過 EMA 衰減，模擬「市場記憶」逐漸消退
#
# 4. 布林通道 on FBP
#    對 FBP 計算布林帶，當 FBP 在高位且多次 Bear Fake 累積
#    → 通道上軌易被壓制，做空勝率上升
#
# 5. 信號邏輯
#    做空：FBP > 70 且 FBP 從布林上軌跌回 (空頭假突破累積後衰竭)
#    做多：FBP < 30 且 FBP 從布林下軌站回 (多頭假突破吸籌完成)
# ============================================================

def calc_rma(series, period):
    """Wilder's RMA，與 TradingView ta.rsi 一致"""
    return series.ewm(alpha=1/period, min_periods=period, adjust=False).mean()


def detect_false_breakouts(df, lookback=5):
    """
    偵測假突破並回傳兩個 float 序列：
      bear_fake_strength: 每根 K 棒的空頭假突破強度 (0~1)
      bull_fake_strength: 每根 K 棒的多頭假突破強度 (0~1)

    強度定義 = 假突破的「刺穿幅度 / 當根實體大小」，越誇張越強
    """
    # 前 N 根的最高價與最低價 (不含本根)
    prev_high = df['high'].shift(1).rolling(window=lookback).max()
    prev_low  = df['low'].shift(1).rolling(window=lookback).min()

    body_size = (df['high'] - df['low']).replace(0, np.nan)  # 避免除以零

    # ── 空頭假突破 (Bear Fake) ──
    # 高點刺破前高，但收盤回到前高之下
    bear_pierce  = (df['high'] > prev_high) & (df['close'] < prev_high)
    bear_overshoot = (df['high'] - prev_high).clip(lower=0) / body_size
    bear_fake_strength = bear_overshoot.where(bear_pierce, 0).fillna(0)

    # ── 多頭假突破 (Bull Fake) ──
    # 低點刺破前低，但收盤回到前低之上
    bull_pierce    = (df['low'] < prev_low) & (df['close'] > prev_low)
    bull_overshoot = (prev_low - df['low']).clip(lower=0) / body_size
    bull_fake_strength = bull_overshoot.where(bull_pierce, 0).fillna(0)

    return bear_fake_strength, bull_fake_strength


def build_fbp_oscillator(df,
                          len_rsi=14,
                          lookback_fb=5,
                          pressure_decay=10,
                          len_bb=20,
                          mult_bb=2.0):
    """
    計算 FBP 指標核心，回傳附加欄位後的 df

    新增欄位：
      rsi              : 標準 RSI(14)
      bear_fake_str    : 空頭假突破強度
      bull_fake_str    : 多頭假突破強度
      bear_pressure    : 空頭假突破累積壓力 (EMA衰減)
      bull_pressure    : 多頭假突破累積壓力 (EMA衰減)
      fbp              : FBP 震盪指標 (0~100)
      fbp_basis        : FBP 布林帶中軌
      fbp_upper        : FBP 布林帶上軌
      fbp_lower        : FBP 布林帶下軌
      bear_fake_event  : 該根有空頭假突破 (bool)
      bull_fake_event  : 該根有多頭假突破 (bool)
      short_signal     : 做空信號
      long_signal      : 做多信號
    """
    df = df.copy()

    # ── 1. RSI ──
    delta  = df['close'].diff()
    up     = delta.clip(lower=0)
    down   = -1 * delta.clip(upper=0)
    ma_up   = calc_rma(up, len_rsi)
    ma_down = calc_rma(down, len_rsi)
    df['rsi'] = 100 - (100 / (1 + ma_up / ma_down))

    # ── 2. 假突破強度 ──
    bear_str, bull_str = detect_false_breakouts(df, lookback=lookback_fb)
    df['bear_fake_str']   = bear_str
    df['bull_fake_str']   = bull_str
    df['bear_fake_event'] = bear_str > 0
    df['bull_fake_event'] = bull_str > 0

    # ── 3. 壓力累積 (EMA 衰減模擬市場記憶) ──
    # 每次假突破都注入壓力，EMA 讓它隨時間衰減
    # 縮放到 0~50 範圍，方便與 RSI 合成
    alpha = 1 / pressure_decay

    bear_pressure_vals = []
    bull_pressure_vals = []
    bp = 0.0
    pp = 0.0

    for i in range(len(df)):
        # 新壓力注入：假突破強度 * 縮放因子 (50 = 最大壓力單次注入上限)
        bp = bp * (1 - alpha) + min(df['bear_fake_str'].iloc[i] * 30, 30)
        pp = pp * (1 - alpha) + min(df['bull_fake_str'].iloc[i] * 30, 30)
        bear_pressure_vals.append(bp)
        bull_pressure_vals.append(pp)

    df['bear_pressure'] = bear_pressure_vals
    df['bull_pressure'] = bull_pressure_vals

    # ── 4. FBP 合成 ──
    # RSI 作為震盪底座 (50 為中性)
    # bear_pressure 推高 FBP (空方壓力累積 → 市場脆弱偏空)
    # bull_pressure 壓低 FBP (多方吸籌完成 → 市場偏多)
    raw_fbp = df['rsi'] + df['bear_pressure'] - df['bull_pressure']
    # 限制在 0~100 範圍內
    df['fbp'] = raw_fbp.clip(0, 100)

    # ── 5. FBP 布林帶 ──
    df['fbp_basis'] = df['fbp'].rolling(window=len_bb).mean()
    df['fbp_dev']   = mult_bb * df['fbp'].rolling(window=len_bb).std(ddof=0)
    df['fbp_upper'] = df['fbp_basis'] + df['fbp_dev']
    df['fbp_lower'] = df['fbp_basis'] - df['fbp_dev']

    # ── 6. 信號邏輯 ──
    # 做空：FBP 高於 60 且從布林上軌跌回 (假突破壓力衰竭)
    df['short_signal'] = (
        (df['fbp'] < df['fbp_upper']) &
        (df['fbp'].shift(1) >= df['fbp_upper'].shift(1)) &
        (df['fbp'] > 58)
    )
    # 做多：FBP 低於 42 且從布林下軌站回 (假突破吸籌完成)
    df['long_signal'] = (
        (df['fbp'] > df['fbp_lower']) &
        (df['fbp'].shift(1) <= df['fbp_lower'].shift(1)) &
        (df['fbp'] < 42)
    )

    return df


def build_fbp_chart(df, symbol, timeframe,
                    len_rsi=14,
                    lookback_fb=5,
                    pressure_decay=10,
                    len_bb=20,
                    mult_bb=2.0):
    """
    生成 FBP 假突破壓力震盪指標圖表 (主圖 + 副圖)
    對應 app.py 的呼叫介面：build_fbp_chart(df, symbol, timeframe)
    """

    # 計算所有指標
    df = build_fbp_oscillator(df,
                               len_rsi=len_rsi,
                               lookback_fb=lookback_fb,
                               pressure_decay=pressure_decay,
                               len_bb=len_bb,
                               mult_bb=mult_bb)

    df = df.dropna().tail(300)

    short_pts = df[df['short_signal']]
    long_pts  = df[df['long_signal']]
    bear_fakes = df[df['bear_fake_event']]
    bull_fakes = df[df['bull_fake_event']]

    # ── 建立主副圖 ──
    fig = make_subplots(
        rows=2, cols=1,
        shared_xaxes=True,
        row_heights=[0.65, 0.35],
        vertical_spacing=0.03,
        subplot_titles=(
            f"{symbol} - {timeframe} K線圖 (假突破標記)",
            "FBP 假突破壓力震盪指標 (False Breakout Pressure)"
        )
    )

    # ==========================================
    # Row 1：主圖 K線 + 假突破標記 + 進場信號
    # ==========================================
    fig.add_trace(go.Candlestick(
        x=df['timestamp'],
        open=df['open'], high=df['high'], low=df['low'], close=df['close'],
        name='K線',
        increasing_line_color='#26A69A',
        decreasing_line_color='#EF5350'
    ), row=1, col=1)

    # 空頭假突破：K棒上方標記橘色菱形
    fig.add_trace(go.Scatter(
        x=bear_fakes['timestamp'],
        y=bear_fakes['high'] * 1.002,
        mode='markers',
        marker=dict(symbol='diamond', color='#FF6D00', size=8, opacity=0.85),
        name='空頭假突破 ◆'
    ), row=1, col=1)

    # 多頭假突破：K棒下方標記青色菱形
    fig.add_trace(go.Scatter(
        x=bull_fakes['timestamp'],
        y=bull_fakes['low'] * 0.998,
        mode='markers',
        marker=dict(symbol='diamond', color='#00BCD4', size=8, opacity=0.85),
        name='多頭假突破 ◆'
    ), row=1, col=1)

    # 做空進場信號
    fig.add_trace(go.Scatter(
        x=short_pts['timestamp'],
        y=short_pts['high'] * 1.006,
        mode='markers+text',
        marker=dict(symbol='triangle-down', color='#F44336', size=14),
        text='SELL', textposition='top center',
        textfont=dict(color='#F44336', size=9),
        name='做空信號 ▼'
    ), row=1, col=1)

    # 做多進場信號
    fig.add_trace(go.Scatter(
        x=long_pts['timestamp'],
        y=long_pts['low'] * 0.994,
        mode='markers+text',
        marker=dict(symbol='triangle-up', color='#4CAF50', size=14),
        text='BUY', textposition='bottom center',
        textfont=dict(color='#4CAF50', size=9),
        name='做多信號 ▲'
    ), row=1, col=1)

    # ==========================================
    # Row 2：副圖 FBP + 布林帶 + 壓力分解
    # ==========================================

    # 布林帶填充區域
    fig.add_trace(go.Scatter(
        x=df['timestamp'], y=df['fbp_upper'],
        mode='lines',
        line=dict(color='rgba(180, 180, 180, 0.4)', width=1),
        name='FBP BB Upper', showlegend=False
    ), row=2, col=1)

    fig.add_trace(go.Scatter(
        x=df['timestamp'], y=df['fbp_lower'],
        mode='lines',
        line=dict(color='rgba(180, 180, 180, 0.4)', width=1),
        fill='tonexty',
        fillcolor='rgba(100, 100, 255, 0.08)',
        name='FBP BB Lower', showlegend=False
    ), row=2, col=1)

    # FBP 中軌 (Basis)
    fig.add_trace(go.Scatter(
        x=df['timestamp'], y=df['fbp_basis'],
        mode='lines',
        line=dict(color='rgba(255, 193, 7, 0.6)', width=1, dash='dot'),
        name='FBP Basis', showlegend=False
    ), row=2, col=1)

    # FBP 主線 (顏色依數值變化：高 = 紅壓力區，低 = 綠支撐區)
    # 用兩段著色方式：>50 偏紅，<50 偏綠
    fig.add_trace(go.Scatter(
        x=df['timestamp'], y=df['fbp'],
        mode='lines',
        line=dict(color='#CE93D8', width=2),
        name='FBP'
    ), row=2, col=1)

    # 空頭假突破壓力背景 (當有 bear fake 時，副圖閃橘點)
    fig.add_trace(go.Scatter(
        x=bear_fakes['timestamp'],
        y=bear_fakes['fbp'] + 3,
        mode='markers',
        marker=dict(symbol='circle', color='#FF6D00', size=7, opacity=0.8),
        name='空頭假突破壓力'
    ), row=2, col=1)

    # 多頭假突破吸籌 (當有 bull fake 時，副圖閃青點)
    fig.add_trace(go.Scatter(
        x=bull_fakes['timestamp'],
        y=bull_fakes['fbp'] - 3,
        mode='markers',
        marker=dict(symbol='circle', color='#00BCD4', size=7, opacity=0.8),
        name='多頭假突破吸籌'
    ), row=2, col=1)

    # 做空/做多信號在副圖的呼應標記
    fig.add_trace(go.Scatter(
        x=short_pts['timestamp'],
        y=short_pts['fbp'] + 4,
        mode='markers',
        marker=dict(symbol='triangle-down', color='#F44336', size=11),
        name='做空 (FBP)', showlegend=False
    ), row=2, col=1)

    fig.add_trace(go.Scatter(
        x=long_pts['timestamp'],
        y=long_pts['fbp'] - 4,
        mode='markers',
        marker=dict(symbol='triangle-up', color='#4CAF50', size=11),
        name='做多 (FBP)', showlegend=False
    ), row=2, col=1)

    # 超買超賣參考線
    for level, label in [(70, '超買壓力區'), (50, '中性線'), (30, '超賣支撐區')]:
        fig.add_hline(
            y=level, line_dash='dot',
            line_color='rgba(150,150,150,0.5)',
            row=2, col=1
        )

    # ==========================================
    # 版面設定
    # ==========================================
    fig.update_layout(
        template='plotly_dark',
        hovermode='x unified',
        xaxis_rangeslider_visible=False,
        xaxis2_rangeslider_visible=False,
        height=850,
        showlegend=True,
        legend=dict(yanchor="top", y=0.99, xanchor="left", x=0.01),
        margin=dict(l=50, r=50, t=60, b=40)
    )

    fig.update_yaxes(range=[-5, 105], row=2, col=1)

    return fig
