import pandas as pd
import requests

class DataFetcher:
    def __init__(self, limit=1000):
        # 設定要抓取幾根 K 線
        self.limit = limit

    def fetch_ohlcv(self, symbol, timeframe):
        """
        從 Binance 公開 API 抓取 K 線資料
        symbol: 例如 'BTC/USDT'
        timeframe: 例如 '15m', '1h', '1d'
        """
        # 幣安的 API 格式沒有斜線，要把 'BTC/USDT' 轉換成 'BTCUSDT'
        formatted_symbol = symbol.replace("/", "")
        
        # 幣安 API 網址
        url = "https://api.binance.com/api/v3/klines"
        params = {
            "symbol": formatted_symbol,
            "interval": timeframe,
            "limit": self.limit
        }
        
        try:
            # 發送請求
            response = requests.get(url, params=params)
            response.raise_for_status() # 檢查是否有網路錯誤
            data = response.json()
            
            # 將資料轉換成 Pandas DataFrame，並命名欄位
            df = pd.DataFrame(data, columns=[
                'timestamp', 'open', 'high', 'low', 'close', 'volume', 
                'close_time', 'quote_av', 'trades', 'tb_base_av', 'tb_quote_av', 'ignore'
            ])
            
            # 將時間戳記轉換為易讀的時間格式，並設為 Index
            df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
            #df.set_index('timestamp', inplace=True)
            
            # 將開高低收與成交量轉換為浮點數 (小數) 以便畫圖計算
            for col in ['open', 'high', 'low', 'close', 'volume']:
                df[col] = df[col].astype(float)
                
            return df
            
        except Exception as e:
            print(f"獲取資料失敗: {e}")
            return pd.DataFrame() # 如果失敗，回傳空的 DataFrame，讓 app.py 觸發第 78 行的錯誤提示