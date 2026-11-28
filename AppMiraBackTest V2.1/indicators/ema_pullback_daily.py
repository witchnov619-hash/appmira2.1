import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots

def build_ema_pullback_daily_chart(df, symbol, timeframe):
    df = df.copy()
    
    # 1. 基礎指標計算
    # EMA 50/200
    df['ema50'] = df['close'].ewm(span=50, adjust=False).mean()
    df['ema200'] = df['close'].ewm(span=200, adjust=False).mean()
    
    # RSI (14)
    delta = df['close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
    df['rsi'] = 100 - (100 / (1 + (gain / loss)))
    
    # ATR (14)
    high_low = df['high'] - df['low']
    high_close = (df['high'] - df['close'].shift()).abs()
    low_close = (df['low'] - df['close'].shift()).abs()
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    df['atr'] = tr.rolling(window=14).mean()
    
    # ADX (14) - 趨勢強度
    plus_dm = df['high'].diff().where(lambda x: (x > 0) & (x > -df['low'].diff()), 0)
    minus_dm = (-df['low'].diff()).where(lambda x: (x > 0) & (x > df['high'].diff()), 0)
    tr_smooth = tr.rolling(14).mean()
    plus_di = 100 * (plus_dm.rolling(14).mean() / tr_smooth)
    minus_di = 100 * (minus_dm.rolling(14).mean() / tr_smooth)
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di)
    df['adx'] = dx.rolling(14).mean()

    # 2. 修改後的入场逻辑 (仅做多)
    # A. 趋势过滤器：EMA 50 > EMA 200 且 ADX > 20
    df['trend_ok'] = (df['ema50'] > df['ema200']) & (df['adx'] > 20)
    # B. RSI 閾值限定：45 ~ 75
    df['rsi_ok'] = (df['rsi'] >= 45) & (df['rsi'] <= 75)
    # C. 2-Bar 回調收復邏輯：前一根 Low 低於 EMA50，當前收盤回到 EMA50 以上
    df['pullback_signal'] = (df['low'].shift(1) < df['ema50'].shift(1)) & (df['close'] > df['ema50'])
    
    df['entry_signal'] = df['trend_ok'] & df['rsi_ok'] & df['pullback_signal']

    # 3. 風險模型與追蹤止損模擬
    entry_indices = []
    exit_indices = []
    sl_points = [np.nan] * len(df)
    tp_points = [np.nan] * len(df)
    
    in_pos = False
    stop_loss = 0
    take_profit = 0
    trail_active = False
    
    for i in range(len(df)):
        if i < 200: continue
        
        if not in_pos:
            if df['entry_signal'].iloc[i]:
                in_pos = True
                entry_indices.append(i)
                # 初始止損 1.5 ATR / 初始止盈 4.0 ATR
                stop_loss = df['close'].iloc[i] - (df['atr'].iloc[i] * 1.5)
                take_profit = df['close'].iloc[i] + (df['atr'].iloc[i] * 4.0)
                trail_active = False
                sl_points[i] = stop_loss
                tp_points[i] = take_profit
        else:
            # 檢查是否達到追蹤止損觸發點 (+2 ATR)
            if not trail_active and df['high'].iloc[i] >= (df['close'].iloc[entry_indices[-1]] + 2 * df['atr'].iloc[i]):
                trail_active = True
            
            # 如果追蹤開啟，止損上移至 (當前價格 - 1 ATR)，且僅上調
            if trail_active:
                new_sl = df['close'].iloc[i] - df['atr'].iloc[i]
                stop_loss = max(stop_loss, new_sl)
            
            sl_points[i] = stop_loss
            tp_points[i] = take_profit
            
            # 出場邏輯
            if df['low'].iloc[i] <= stop_loss or df['high'].iloc[i] >= take_profit:
                in_pos = False
                exit_indices.append(i)

    df['dynamic_sl'] = sl_points
    df['dynamic_tp'] = tp_points

    # 4. 繪圖
    fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.03, row_heights=[0.6, 0.2, 0.2])
    
    # 主圖：K線與 EMA
    fig.add_trace(go.Candlestick(x=df.index, open=df['open'], high=df['high'], low=df['low'], close=df['close'], name='K線'), row=1, col=1)
    fig.add_trace(go.Scatter(x=df.index, y=df['ema50'], line=dict(color='orange'), name='EMA 50'), row=1, col=1)
    fig.add_trace(go.Scatter(x=df.index, y=df['ema200'], line=dict(color='blue'), name='EMA 200'), row=1, col=1)
    fig.add_trace(go.Scatter(x=df.index, y=df['dynamic_sl'], name='動態止損', line=dict(color='red', dash='dot')), row=1, col=1)
    
    # 標記訊號
    entries = df.iloc[entry_indices]
    exits = df.iloc[exit_indices]
    fig.add_trace(go.Scatter(x=entries.index, y=entries['low'] * 0.96, mode='markers+text', text="BUY", marker=dict(symbol='triangle-up', color='lime', size=12), name='入場'), row=1, col=1)
    fig.add_trace(go.Scatter(x=exits.index, y=exits['high'] * 1.04, mode='markers+text', text="EXIT", marker=dict(symbol='triangle-down', color='white', size=12), name='出場'), row=1, col=1)
    
    # 副圖 1：ADX 趨勢強度
    fig.add_trace(go.Scatter(x=df.index, y=df['adx'], name='ADX (需 > 20)', line=dict(color='purple')), row=2, col=1)
    fig.add_hline(y=20, line_dash="dash", line_color="gray", row=2, col=1)
    
    # 副圖 2：RSI 動量區間
    fig.add_trace(go.Scatter(x=df.index, y=df['rsi'], name='RSI (45-75)', line=dict(color='cyan')), row=3, col=1)
    fig.add_hrect(y0=45, y1=75, fillcolor="green", opacity=0.1, line_width=0, row=3, col=1)

    fig.update_layout(title=f"📈 {symbol} EMA Pullback Engine (日線量化版)", template='plotly_dark', height=900, xaxis_rangeslider_visible=False)
    return fig