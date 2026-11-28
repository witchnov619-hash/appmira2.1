import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots

def build_btc_mean_reversion_chart(df, symbol, timeframe):
    df = df.copy()
    
    # --- 1. 基礎指標計算 ---
    # EMA 200 (趨勢過濾)
    df['ema200'] = df['close'].ewm(span=200, adjust=False).mean()
    
    # RSI 14
    delta = df['close'].diff()
    gain = delta.where(delta > 0, 0).rolling(window=14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
    df['rsi'] = 100 - (100 / (1 + (gain / loss)))
    
    # Stochastic (14, 3)
    low_14 = df['low'].rolling(window=14).min()
    high_14 = df['high'].rolling(window=14).max()
    df['stoch_k'] = 100 * (df['close'] - low_14) / (high_14 - low_14)
    df['stoch_d'] = df['stoch_k'].rolling(window=3).mean()
    
    # ATR 14 (用於動態風控)
    tr = pd.concat([
        (df['high'] - df['low']),
        (df['high'] - df['close'].shift()).abs(),
        (df['low'] - df['close'].shift()).abs()
    ], axis=1).max(axis=1)
    df['atr'] = tr.rolling(window=14).mean()

    # --- 2. 優化後的入場邏輯 ---
    # Long: RSI < 20 + Stoch < 25 + 價格高於 EMA200 的 90% (確保大趨勢向上)
    df['long_signal'] = (df['rsi'] < 20) & (df['stoch_k'] < 25) & (df['close'] > df['ema200'] * 0.95)
    
    # Short: RSI > 65 + Stoch > 75 + 價格低於 EMA200 (確保大趨勢向下)
    df['short_signal'] = (df['rsi'] > 65) & (df['stoch_k'] > 75) & (df['close'] < df['ema200'])

    # --- 3. 交易模擬與 ATR 風控 ---
    entries, exits = [], []
    sl_vals, tp_vals = [np.nan]*len(df), [np.nan]*len(df)
    in_pos = 0 # 0:無, 1:多, -1:空
    entry_price = 0
    cur_sl, cur_tp = 0, 0
    
    for i in range(len(df)):
        if i < 200: continue
        
        # 入場邏輯
        if in_pos == 0:
            if df['long_signal'].iloc[i]:
                in_pos = 1
                entry_price = df['close'].iloc[i]
                # 優化：1.5x ATR 止損 / 3x ATR 止盈
                cur_sl = entry_price - (df['atr'].iloc[i] * 1.5)
                cur_tp = entry_price + (df['atr'].iloc[i] * 3.0)
                entries.append((i, 'LONG'))
            elif df['short_signal'].iloc[i]:
                in_pos = -1
                entry_price = df['close'].iloc[i]
                cur_sl = entry_price + (df['atr'].iloc[i] * 1.5)
                cur_tp = entry_price - (df['atr'].iloc[i] * 3.0)
                entries.append((i, 'SHORT'))
        
        # 出場邏輯
        else:
            sl_vals[i], tp_vals[i] = cur_sl, cur_tp
            if in_pos == 1:
                if df['low'].iloc[i] <= cur_sl or df['high'].iloc[i] >= cur_tp:
                    in_pos = 0
                    exits.append(i)
            elif in_pos == -1:
                if df['high'].iloc[i] >= cur_sl or df['low'].iloc[i] <= cur_tp:
                    in_pos = 0
                    exits.append(i)

    # --- 4. 繪圖 ---
    fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.03, row_heights=[0.6, 0.2, 0.2])
    
    # K線與指標
    fig.add_trace(go.Candlestick(x=df.index, open=df['open'], high=df['high'], low=df['low'], close=df['close'], name='BTC'), row=1, col=1)
    fig.add_trace(go.Scatter(x=df.index, y=df['ema200'], line=dict(color='yellow', width=1.5), name='EMA 200'), row=1, col=1)
    
    # 標記進出場
    for idx, side in entries:
        color = 'lime' if side == 'LONG' else 'red'
        fig.add_trace(go.Scatter(x=[df.index[idx]], y=[df['close'].iloc[idx]], mode='markers', marker=dict(symbol='circle', color=color, size=10), showlegend=False), row=1, col=1)
    
    # 副圖 1: RSI (20/65)
    fig.add_trace(go.Scatter(x=df.index, y=df['rsi'], name='RSI', line=dict(color='cyan')), row=2, col=1)
    fig.add_hline(y=65, line_dash="dash", line_color="red", row=2, col=1)
    fig.add_hline(y=20, line_dash="dash", line_color="lime", row=2, col=1)
    
    # 副圖 2: Stochastic
    fig.add_trace(go.Scatter(x=df.index, y=df['stoch_k'], name='Stoch K', line=dict(color='white', width=1)), row=3, col=1)
    fig.add_trace(go.Scatter(x=df.index, y=df['stoch_d'], name='Stoch D', line=dict(color='orange', width=1)), row=3, col=1)

    fig.update_layout(title=f"📊 {symbol} Optimized Mean Reversion (ATR Fix)", template='plotly_dark', height=900, xaxis_rangeslider_visible=False)
    return fig