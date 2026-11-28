import pandas as pd
import numpy as np
import plotly.graph_objects as go

def calc_smoothed_ema(series, ema_len, sma_len=5):
    """計算作者特製的平滑版均線: ta.sma(ta.ema(close, length), 5)"""
    ema = series.ewm(span=ema_len, adjust=False).mean()
    return ema.rolling(window=sma_len).mean()

def build_vegas_200_bv_chart(df, symbol, timeframe):
    """計算 Vegas+200+Big Vol 指標並生成圖表"""
    df = df.copy()
    
    # ==========================================
    # 1. 計算平滑版 Vegas 通道
    # ==========================================
    df['ema144'] = calc_smoothed_ema(df['close'], 144)
    df['ema169'] = calc_smoothed_ema(df['close'], 169)
    df['ema288'] = calc_smoothed_ema(df['close'], 288)
    df['ema338'] = calc_smoothed_ema(df['close'], 338)
    
    # 日線級別才顯示 576, 676
    is_daily = True if timeframe in ['1d', '1w'] else False
    if is_daily:
        df['ema576'] = calc_smoothed_ema(df['close'], 576)
        df['ema676'] = calc_smoothed_ema(df['close'], 676)
    
    # ==========================================
    # 2. 計算 200 雙均線
    # ==========================================
    df['ema200'] = calc_smoothed_ema(df['close'], 200)
    df['ma200'] = df['close'].rolling(window=200).mean()
    
    # ==========================================
    # 3. 144 / 169 黃金交叉訊號
    # ==========================================
    df['crossover_144_169'] = (df['ema144'] > df['ema169']) & (df['ema144'].shift(1) <= df['ema169'].shift(1))
    
    # ==========================================
    # 4. Big Vol BOX (巨量吞噬框) 邏輯
    # ==========================================
    # avg = ta.sma(volume,60) | std = ta.stdev(volume,60)
    df['vol_avg'] = df['volume'].rolling(window=60).mean()
    df['vol_std'] = df['volume'].rolling(window=60).std(ddof=0)
    
    # condition = (volume-avg) > 4*std
    df['big_vol_condition'] = (df['volume'] - df['vol_avg']) > (4 * df['vol_std'])
    
    # 只保留最後 300 根以確保瀏覽器流暢 (前面用來暖身均線)
    df = df.tail(300).reset_index(drop=True)

    # ==========================================
    # 5. 建立 Plotly 圖表
    # ==========================================
    fig = go.Figure()
    
    # [Layer 1] K 線圖
    fig.add_trace(go.Candlestick(
        x=df['timestamp'],
        open=df['open'], high=df['high'], low=df['low'], close=df['close'],
        name='K線',
        increasing_line_color='#26A69A', decreasing_line_color='#EF5350'
    ))
    
    # [Layer 2] Vegas 通道 (144, 169) - 橘紅色系
    fig.add_trace(go.Scatter(x=df['timestamp'], y=df['ema144'], mode='lines', line=dict(width=0), hoverinfo='skip', showlegend=False))
    fig.add_trace(go.Scatter(x=df['timestamp'], y=df['ema169'], mode='lines', line=dict(width=0), fill='tonexty', fillcolor='rgba(255, 165, 0, 0.15)', name='144-169 通道'))
    
    # [Layer 3] Vegas 通道 (288, 338) - 淺綠色系
    fig.add_trace(go.Scatter(x=df['timestamp'], y=df['ema288'], mode='lines', line=dict(width=0), hoverinfo='skip', showlegend=False))
    fig.add_trace(go.Scatter(x=df['timestamp'], y=df['ema338'], mode='lines', line=dict(width=0), fill='tonexty', fillcolor='rgba(0, 255, 0, 0.15)', name='288-338 通道'))
    
    # [Layer 4] Vegas 通道 (576, 676) - 只有日線顯示
    if is_daily:
        fig.add_trace(go.Scatter(x=df['timestamp'], y=df['ema576'], mode='lines', line=dict(width=0), hoverinfo='skip', showlegend=False))
        fig.add_trace(go.Scatter(x=df['timestamp'], y=df['ema676'], mode='lines', line=dict(width=0), fill='tonexty', fillcolor='rgba(128, 128, 128, 0.15)', name='576-676 通道'))
    
    # [Layer 5] EMA 200 與 MA 200
    fig.add_trace(go.Scatter(x=df['timestamp'], y=df['ema200'], mode='lines', line=dict(color='yellow', width=2), name='EMA 200'))
    fig.add_trace(go.Scatter(x=df['timestamp'], y=df['ma200'], mode='lines', line=dict(color='blue', width=2), name='MA 200'))
    
    # [Layer 6] 144 交叉 169 訊號 (原版是 ✌️, Plotly 用文字與圖標代替)
    cross_pts = df[df['crossover_144_169']]
    fig.add_trace(go.Scatter(
        x=cross_pts['timestamp'], y=cross_pts['low'] * 0.99,
        mode='markers+text', marker=dict(symbol='triangle-up', color='orange', size=12),
        text="✌️", textposition="bottom center", textfont=dict(size=16),
        name='144 Cross 169'
    ))

    # [Layer 7] Big Vol BOX (畫巨量黃色方框)
    # 根據 timeframe 決定方框向右延伸的時間長度 (原版是延伸 20 根 K 線)
    tf_delta_map = {
        '1m': pd.Timedelta(minutes=1), '5m': pd.Timedelta(minutes=5),
        '15m': pd.Timedelta(minutes=15), '30m': pd.Timedelta(minutes=30),
        '1h': pd.Timedelta(hours=1), '2h': pd.Timedelta(hours=2),
        '4h': pd.Timedelta(hours=4), '12h': pd.Timedelta(hours=12),
        '1d': pd.Timedelta(days=1), '1w': pd.Timedelta(weeks=1)
    }
    bar_delta = tf_delta_map.get(timeframe, pd.Timedelta(hours=1))

    big_vols = df[df['big_vol_condition']]
    for _, row in big_vols.iterrows():
        start_time = row['timestamp']
        end_time = start_time + (bar_delta * 20) # 往右畫 20 根
        
        fig.add_shape(
            type="rect",
            x0=start_time, y0=row['low'],
            x1=end_time, y1=row['high'],
            line=dict(color="rgba(255, 255, 0, 0.8)", width=1),
            fillcolor="rgba(255, 255, 0, 0.2)",
            layer="below" # 畫在 K 線下方
        )

    # ==========================================
    # 6. 版面與坐標軸設定
    # ==========================================
    fig.update_layout(
        title=f"{symbol} | {timeframe} | Vegas+200+Big Vol by RSU",
        yaxis_title='價格 (USDT)',
        xaxis_rangeslider_visible=False,
        template='plotly_dark',
        hovermode='x unified',
        legend=dict(yanchor="top", y=0.99, xanchor="left", x=0.01),
        margin=dict(l=50, r=50, t=50, b=50)
    )

    return fig