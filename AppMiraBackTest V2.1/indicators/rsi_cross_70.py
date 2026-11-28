import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

def build_rsi_cross_70_chart(
    df, symbol, timeframe, rsi_length=14, overbought=70, oversold=30,
    exit_level=50, rsi_level=None,
):
    """繪製 RSI 超買做空／超賣做多訊號圖。

    ``rsi_level`` 僅保留相容性，新的主程式使用 overbought/oversold。
    """
    df = df.copy()

    if rsi_level is not None:
        overbought = rsi_level
    
    # 1. 計算 RSI (還原 Wilder's Smoothing 邏輯)
    delta = df['close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=rsi_length).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=rsi_length).mean()
    
    # 計算初始均值後的 Wilder's 平滑
    for i in range(rsi_length, len(df)):
        gain.iloc[i] = (gain.iloc[i-1] * (rsi_length - 1) + (delta.iloc[i] if delta.iloc[i] > 0 else 0)) / rsi_length
        loss.iloc[i] = (loss.iloc[i-1] * (rsi_length - 1) + (-delta.iloc[i] if delta.iloc[i] < 0 else 0)) / rsi_length
    
    rs = gain / loss
    df['rsi'] = 100 - (100 / (1 + rs))
    
    # 2. 超買做空、超賣做多；回到 RSI 中線平倉
    df['short_condition'] = df['rsi'] > overbought
    df['long_condition'] = df['rsi'] < oversold
    df['short_exit_condition'] = (df['rsi'] < exit_level) & (df['rsi'].shift(1) >= exit_level)
    df['long_exit_condition'] = (df['rsi'] > exit_level) & (df['rsi'].shift(1) <= exit_level)
    
    # 3. 建立圖表 (主圖 K 線 + 副圖 RSI)
    fig = make_subplots(
        rows=2, cols=1, 
        shared_xaxes=True, 
        vertical_spacing=0.05, 
        row_heights=[0.7, 0.3]
    )
    
    # --- 主圖: K 線 ---
    fig.add_trace(go.Candlestick(
        x=df.index, open=df['open'], high=df['high'], low=df['low'], close=df['close'],
        name='K線'
    ), row=1, col=1)
    
    # --- 副圖: RSI ---
    fig.add_trace(go.Scatter(
        x=df.index, y=df['rsi'], line=dict(color='#2962FF', width=2), name='RSI'
    ), row=2, col=1)
    
    # 加入超買、超賣與中線
    fig.add_hline(y=overbought, line_dash="dash", line_color="red", row=2, col=1)
    fig.add_hline(y=oversold, line_dash="dash", line_color="lime", row=2, col=1)
    fig.add_hline(y=exit_level, line_dash="dot", line_color="gray", row=2, col=1)
    
    # 4. 標記買賣訊號 (標註在 RSI 圖表上)
    shorts = df[df['short_condition']]
    longs = df[df['long_condition']]
    exits = df[df['short_exit_condition'] | df['long_exit_condition']]

    fig.add_trace(go.Scatter(
        x=shorts.index, y=shorts['rsi'], mode='markers',
        marker=dict(symbol='triangle-down', color='red', size=10),
        name='做空（RSI 超買）'
    ), row=2, col=1)
    
    fig.add_trace(go.Scatter(
        x=longs.index, y=longs['rsi'], mode='markers',
        marker=dict(symbol='triangle-up', color='lime', size=12),
        name='做多（RSI 超賣）'
    ), row=2, col=1)
    
    fig.add_trace(go.Scatter(
        x=exits.index, y=exits['rsi'], mode='markers',
        marker=dict(symbol='circle', color='orange', size=8),
        name='平倉（RSI 回到中線）'
    ), row=2, col=1)
    
    # 5. 設定版面
    fig.update_layout(
        title=f"📈 {symbol} ({timeframe}) - RSI 超買做空／超賣做多策略",
        xaxis_rangeslider_visible=False,
        height=800,
        template='plotly_dark',
        hovermode="x unified"
    )
    fig.update_yaxes(title_text="價格", row=1, col=1)
    fig.update_yaxes(title_text="RSI", range=[0, 100], row=2, col=1)
    
    return fig
