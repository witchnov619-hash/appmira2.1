# Handoff — AppMiraBackTest 專案交接文件

給接手這個專案的 AI（新對話）看的。使用者是這個 Streamlit 加密貨幣技術指標/回測工具的開發者，
持續在同一個專案上迭代。請先讀完這份文件再開始動作。

## 1. 專案是什麼

BTC/加密貨幣技術指標視覺化 + 回測工具，用 Streamlit 跑。使用者會：
1. 選幣種/時間週期/技術指標
2. 看指標畫在K棒圖上長什麼樣子
3. 對有回測功能的指標，調參數、跑回測、看勝率/盈虧、用「自動迭代」按鈕爬參數空間找更好的設定

啟動指令：
```
streamlit run AppMira.py
```
（不能用 `python AppMira.py` 或 `python streamlit run ...` 直接執行，Streamlit app 一定要用
`streamlit run` 啟動，之前使用者遇過這個坑。）

## 2. 檔案結構與各自的角色

```
AppMira.py           — Streamlit 前端主程式：側邊欄、參數面板、圖表/回測結果顯示、
                        六個「策略分派點」（見下方第 4 節）都在這裡
MiraBackTest.py       — 回測引擎：每個有回測功能的策略都在這裡有一組
                        run_backtest_xxx() / iterate_auto_xxx() / iterate_up_xxx() /
                        iterate_down_xxx() / xxx_default_params() / XXX_PARAM_META
indicators/           — 每個技術指標一支檔案，都要 export build_xxx_chart(df, symbol,
                        timeframe, **params) -> go.Figure（用 Plotly 畫圖）
data_fetcher.py        — 從 Binance 抓 OHLCV，df 欄位：timestamp, open, high, low, close,
                        volume, close_time...
Readme_v2.txt          — 舊的架構說明文件（部分內容已過時，行數對不上，但整體設計理念還準確）
有用的回收桶/           — 舊版本備份，純參考，不是活躍程式碼，不要去改裡面的東西
```

**⚠️ app.py 是另一支「已棄用/半殘」的獨立程式，不是這次工作的主線：**
它 import 了 28 個 indicators 模組，其中 21 個只剩 `__pycache__` 裡的 `.pyc`
（原始碼已被使用者刪除，**這是使用者自己刻意的行為，不是遺失**，使用者已明確表示
「那 21 個消失指標並沒有遺失 是我不再使用」）。目前的開發主線是 `AppMira.py` +
`MiraBackTest.py`，這兩支用到的指標原始碼都完整。除非使用者特別要求，**不要主動去
修 app.py 或幫它把缺的指標補回來**。

## 3. 這次對話做了什麼（新增 VPC-BB 價差拒絕指標）

使用者丟了一支別的框架格式的策略檔案（`compute()`/`generate_signals()`/`PARAM_SPACE`
風格，來自另一個有 `run_lab.py`/`engine.py`/`data_loader`/`timeutils` 的獨立回測框架），
要求「新增這個策略」。**我沒有照搬那個框架的介面**，而是把核心訊號邏輯移植進這個專案
自己的規格：

- 訊號來源：報告 3.2 節驗證過的「無背書上漲」（過去 N 根漲幅 > 門檻，但 VPC 中樞 <
  BB 中軌，缺乏量能背書）→ 只做空。**沒有**採用報告 3.3 節那個引用其他研究、未經自己
  驗證的訊號。
- 新增檔案：`indicators/vpc_bb_spread.py`
  - `compute_vpc_bb_spread()` — 算 vpc_mid / bb_mid / spread / reject_setup 等欄位
  - `build_vpc_bb_spread_chart()` — 主圖：K棒 + VPC/BB中樞疊圖（上）+ 價差%（下）
  - `simulate_vpc_bb_trades()` — 模擬只做空交易，回傳每筆進出場明細（含出場類型：
    stop_loss / take_profit / time）
  - `build_vpc_bb_exit_chart()` — 第二張圖：K棒圖疊上進場/停損出場/停利出場/時間出場
    標記，以及每筆交易持倉期間的停損/停利價位虛線帶
- `MiraBackTest.py` 新增：`VPC_PARAM_META`、`vpc_default_params()`、`run_backtest_vpc()`
  （只做空，停損/停利/持倉根數三選一出場，先到先出，無手續費/滑點）、
  `iterate_auto_vpc()` / `iterate_up_vpc()` / `iterate_down_vpc()`
- `AppMira.py` 六個接點都串好：import、`STRATEGY_LIST`、`BACKTEST_STRATEGIES`、
  `STRATEGY_PARAM_META`、`STRATEGY_DEFAULT_PARAMS`、三個迭代按鈕的 elif 分支、
  即時回測 `run_backtest` 的 elif 分支、圖表分派區（同時畫兩張圖：`fig` 主圖 +
  `fig2` 進出場位置圖）

**⚠️ 停損/停利/持倉根數的預設值（stop_loss_pct=1.0, take_profit_pct=0.6,
max_hold_bars=24）是我自己猜的起始值，來源報告完全沒有驗證過這組出場規則。**
使用者還沒有實際用「自動迭代」按鈕跑過真實資料驗證這組參數，這是待辦事項，
新對話如果使用者問「這個策略準不準」，要如實說明這點，不要暗示這是驗證過的結果。

### 已知/曾修過的坑
- **`st.plotly_chart()` 預設 `theme="streamlit"` 會蓋掉圖表自訂的顏色**（背景、字體
  顏色都會被 Streamlit 自己的主題覆蓋，即使你在 `fig.update_layout()` 裡設了
  `paper_bgcolor`/`font.color` 也沒用）。已經在 `AppMira.py` 的兩處
  `st.plotly_chart(...)` 呼叫加上 `theme=None` 修掉，**這個修改是全域的，會影響所有
  策略的圖表顯示**（附帶修好了 CCI/MZ 等原本也設 `plotly_dark` 但被蓋掉的圖）。
  之後如果新增/修改任何圖表相關功能、發現顏色設定「怎麼改都沒用」，先檢查
  `st.plotly_chart` 呼叫有沒有帶 `theme=None`，不要先懷疑是 Plotly 語法錯。

## 4. 新增一個「有回測功能」指標的標準流程（六個接點）

1. `indicators/xxx.py`：`build_xxx_chart(df, symbol, timeframe, **params) -> go.Figure`
2. `MiraBackTest.py`：`XXX_PARAM_META`（dict，每個參數是
   `(default, lo, hi, step, label)` tuple）、`xxx_default_params()`、
   `run_backtest_xxx(df, params) -> dict`（含 total_trades/win_rate/total_pnl/
   avg_pnl/max_drawdown/profit_factor/trades）、`iterate_auto_xxx()` /
   `iterate_up_xxx()` / `iterate_down_xxx()`（用共用的 `_shift_params_meta()` 和
   `score()` helper）
3. `AppMira.py` 六處都要加：import、`STRATEGY_LIST`、`BACKTEST_STRATEGIES`、
   `STRATEGY_PARAM_META`、`STRATEGY_DEFAULT_PARAMS`、三個迭代按鈕的 if/elif 分支
   （自動/向上/向下）、即時回測 dispatch 的 if/elif、圖表 dispatch 的 if/elif

可以直接參考 VPC-BB 策略的寫法（跟 CCI/MR/RSI 那幾支比對），是目前最新加進去的完整範例。

## 5. 環境備註

- 使用者在 Windows 本機跑，Python 環境路徑：
  `C:\Users\witch\AppData\Local\Programs\Python\Python312\python.exe`
  （曾經誤用另一個 `C:\msys64\ucrt64\bin\python.exe`，兩個環境裝的套件不一樣，
  如果之後又出現「明明裝了套件卻 ModuleNotFoundError」，先確認是不是抓錯 python）
- 專案路徑：`C:\交易所工作\BTC程式文件-新\逼圈工作\Clauder3appMira\AppMiraBackTest`
- 這次壓縮包不含 `__pycache__`（純快取，重新執行會自動生成，帶著只會佔空間跟造成
  「怎麼有些指標只剩 pyc」的誤解）

## 6. 建議新對話開場先做的事

把這個 zip 解壓後，先看一下 `AppMira.py` 裡 `STRATEGY_LIST` 附近的六個接點和
`indicators/vpc_bb_spread.py` 當範例，了解目前架構長怎樣，再問使用者這次想做什麼。
不用重新分析整個專案結構（這份文件已經涵蓋），除非使用者的需求牽涉到還沒提過的
部分。
