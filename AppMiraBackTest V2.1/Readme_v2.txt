================================================================================
  Readme_v2.txt
  AppMira 模組化拆分架構說明
  版本：2.0 → 模組化重構
================================================================================

【目錄】
  1.  重構背景與目的
  2.  新舊檔案對照
  3.  檔案結構總覽
  4.  各檔案職責說明
  5.  模組間呼叫關係圖
  6.  新增技術指標的標準流程（3步驟）
  7.  新增回測指標模組的標準流程
  8.  Session State 架構
  9.  ctx_key 隔離機制（多幣種 / 多時間週期）
 10.  自動迭代重複防護機制
 11.  歷史紀錄 JSON 格式
 12.  啟動方式
 13.  已知限制與後續擴充方向

================================================================================
1. 重構背景與目的
================================================================================

原版 AppMiraBackTest.py 將「UI 中樞、回測引擎、指標圖表、歷史管理」
全部混合在單一檔案中，目前約 555 行。
預期加入更多技術指標後將輕易突破千行，造成：
  - 維護困難：改 UI 要跳過大量回測邏輯
  - 難以擴充：加指標需要在不熟悉的回測段落中謹慎插入
  - 測試困難：回測引擎無法獨立測試

重構原則：
  「讓每個檔案只做一件事，對外暴露乾淨的介面。」

================================================================================
2. 新舊檔案對照
================================================================================

  舊版                      →  新版（用途）
  ─────────────────────────────────────────────────────────────────────
  AppMiraBackTest.py        →  AppMira.py       UI 中樞（Streamlit 入口）
                            →  MiraBackTest.py  回測 & 迭代引擎（純 Python）

  AppMiraBackTest.py 本身保留作為歷史備份，不再作為啟動入口。
  新的啟動指令改為：streamlit run AppMira.py

================================================================================
3. 檔案結構總覽
================================================================================

專案根目錄/
├── AppMira.py                ← ★ Streamlit 入口，主程式（約 362 行）
├── MiraBackTest.py           ← ★ 回測 & 迭代引擎，純 Python（約 307 行）
├── AppMiraBackTest.py        ← 舊版備份（可刪除）
├── fbp_params_history.json   ← 自動生成，歷史參數紀錄
├── data_fetcher.py           ← OHLCV 資料抓取（Binance）
├── indicators/
│   ├── fbp_oscillator.py     ← FBP 指標（build_fbp_oscillator / build_fbp_chart）
│   └── （未來新增的指標模組）
├── README1_FBP.md            ← FBP 指標邏輯說明
├── README_BackTest.txt       ← 回測系統說明（v2.0）
└── Readme_v2.txt             ← 本檔，模組化架構說明

================================================================================
4. 各檔案職責說明
================================================================================

【AppMira.py — UI 中樞】
  負責：
    - Streamlit 頁面設定與標題
    - Session State 初始化與管理
    - 側邊欄：幣種 / 時間週期 / 技術指標選單 / 參數面板
    - 資料獲取與快取（DataFetcher）
    - 五大迭代按鈕的 UI 邏輯（呼叫 MiraBackTest 執行實際運算）
    - 績效儀表板渲染
    - 技術指標圖表分派（if/elif 對應各指標）
    - 歷史紀錄管理面板

  不負責：
    - 任何數值計算（全委派給 MiraBackTest）
    - 指標內部計算邏輯（委派給 indicators/）

  對外依賴：
    from MiraBackTest import (
        PARAMS_FILE, PARAM_META, default_params,
        load_history, save_history, append_to_history,
        run_backtest, iterate_auto, iterate_up, iterate_down,
    )
    from indicators.fbp_oscillator import build_fbp_chart
    from data_fetcher import DataFetcher

─────────────────────────────────────────────────────────────────────────────

【MiraBackTest.py — 回測 & 迭代引擎】
  負責：
    - PARAM_META 參數元資料定義
    - default_params() 預設值
    - JSON 歷史紀錄 I/O（load / save / append）
    - run_backtest()：模擬進出場、PnL 計算、績效指標彙整
    - score()：綜合評分公式
    - _shift_params()：參數步長移動（含型別保護）
    - iterate_auto / iterate_up / iterate_down

  不負責：
    - 任何 Streamlit UI（不 import streamlit）
    - 圖表繪製
    - 資料獲取

  可獨立執行 / 測試：
    python MiraBackTest.py 可直接 import 使用，不需 Streamlit 環境。

─────────────────────────────────────────────────────────────────────────────

【indicators/fbp_oscillator.py — 指標模組】
  負責：
    - build_fbp_oscillator()：計算 FBP 指標所有欄位（不含 UI）
    - build_fbp_chart()：生成 Plotly 圖表物件（不含 Streamlit 呼叫）

  MiraBackTest 依賴：build_fbp_oscillator（回測計算用）
  AppMira 依賴：     build_fbp_chart（圖表渲染用）

================================================================================
5. 模組間呼叫關係圖
================================================================================

  ┌─────────────────────────────────────────────┐
  │              AppMira.py (UI 中樞)            │
  │                                             │
  │  sidebar / buttons / dashboard / history    │
  └──────────┬──────────────────────┬───────────┘
             │  import               │  import
             ▼                       ▼
  ┌──────────────────┐    ┌──────────────────────────┐
  │  MiraBackTest.py │    │  indicators/             │
  │                  │    │    fbp_oscillator.py      │
  │  run_backtest()  │    │    （未來更多指標模組）   │
  │  iterate_auto()  │    │                          │
  │  iterate_up()    │    │  build_fbp_chart()       │
  │  iterate_down()  │    │  build_xxx_chart()       │
  │  append_history()│    └──────────────────────────┘
  └────────┬─────────┘               ▲
           │  import                  │  import（回測計算用）
           ▼                          │
  ┌──────────────────┐    ┌──────────┴───────────────┐
  │  indicators/     │    │  MiraBackTest.py 也       │
  │  fbp_oscillator  │◄───│  import fbp_oscillator    │
  │  build_fbp_osc() │    │  (build_fbp_oscillator)   │
  └──────────────────┘    └──────────────────────────┘

  DataFetcher ← AppMira.py（資料獲取，不流入 MiraBackTest）

================================================================================
6. 新增技術指標的標準流程（3 步驟）
================================================================================

步驟 1 — 建立指標模組
  在 indicators/ 新增 your_indicator.py，實作：
    build_your_indicator_chart(df, symbol, timeframe, **params) -> go.Figure

步驟 2 — 在 AppMira.py 頂部 import
  from indicators.your_indicator import build_your_indicator_chart

步驟 3 — 在兩處加入一行
  A. STRATEGY_LIST 追加名稱：
       STRATEGY_LIST = [
           "FBP 假突破壓力震盪指標",
           "你的新指標名稱",         ← 加這行
       ]

  B. 圖表分派區的 elif：
       elif selected_strategy == "你的新指標名稱":
           fig = build_your_indicator_chart(df, symbol, timeframe)

  ✅ 完成。不需修改 MiraBackTest.py 的任何一行。

================================================================================
7. 新增回測指標模組的標準流程
================================================================================

若新指標也需要回測功能（有自己的進出場訊號），有兩種方式：

方式 A（推薦）— 擴充 MiraBackTest.py
  在 MiraBackTest.py 中新增對應的 run_backtest_xxx() 函式，
  AppMira.py 按 selected_strategy 呼叫不同的回測函式。

方式 B — 獨立回測模組
  建立 MiraBackTest_xxx.py，遵循相同的介面慣例，
  AppMira.py 按需 import。

目前 MiraBackTest.py 的回測引擎綁定 FBP 指標。
未來重構方向：將 run_backtest() 改為接受「訊號產生函式」參數，
使引擎與指標完全解耦。（見第 13 節擴充方向 F）

================================================================================
8. Session State 架構
================================================================================

key                   型別          說明
──────────────────────────────────────────────────────────────────────────────
history               list          所有歷史紀錄（載自 JSON，所有 ctx 共用）
last_df               DataFrame     最後一次抓取的 OHLCV 資料
last_symbol           str           快取對應的幣種
last_tf               str           快取對應的時間週期
ctx_params            dict[str→dict] ctx_key → 該 ctx 的參數 dict
ctx_metrics           dict[str→dict] ctx_key → 該 ctx 的績效 dict

ctx_key 格式：f"{symbol}_{timeframe}"
範例："BTC/USDT_1h"、"ETH/USDT_4h"

================================================================================
9. ctx_key 隔離機制（多幣種 / 多時間週期）
================================================================================

每個 symbol+timeframe 組合擁有獨立的：
  - 參數集（ctx_params[ctx_key]）
  - 績效快取（ctx_metrics[ctx_key]）

切換幣種或時間週期時：
  - 若該 ctx 無紀錄 → 自動初始化為 default_params()
  - 若已有紀錄 → 直接使用，不影響其他 ctx
  - 回復預設 → 只清除當前 ctx，其他 ctx 完全不受影響

歷史 JSON 每筆紀錄附帶 "symbol" / "timeframe" 欄位，
面板顯示時依此過濾，確保：
  - 「選擇參數」下拉只顯示當前 symbol+tf 的選項
  - 歷史管理面板只顯示當前 symbol+tf 的紀錄

================================================================================
10. 自動迭代重複防護機制
================================================================================

自動迭代（🤖）按下時：
  1. 同時計算 current / up / down 三組參數的 score()
  2. 選出最高分者作為新參數
  3. 呼叫 append_to_history(..., skip_if_duplicate=True)
  4. 函式內比對同 symbol/tf 的最後一筆參數：
       - 所有值差距 < 1e-9 → 視為相同，跳過寫入，回傳 False
       - 有任一差異 → 正常寫入，回傳 True
  5. AppMira 依回傳值決定是否顯示 toast 提示

向上 / 向下迭代不啟用此防護（有意調整方向，永遠寫入）。

================================================================================
11. 歷史紀錄 JSON 格式
================================================================================

  {
    "id":        "20240815_143022",         ← 唯一 ID，用於 widget key
    "label":     "向上迭代 [BTC/USDT 1h]", ← 可手動改名
    "created":   "2024-08-15 14:30:22",
    "symbol":    "BTC/USDT",               ← ctx 過濾依據
    "timeframe": "1h",                     ← ctx 過濾依據
    "params":    { ... 7 個參數 ... },
    "metrics":   { total_trades, win_rate, total_pnl,
                   avg_pnl, max_drawdown, profit_factor,
                   trades: [...] }
  }

================================================================================
12. 啟動方式
================================================================================

  # 新版（模組化）
  streamlit run AppMira.py

  # 舊版（備份，功能相同但單檔）
  streamlit run AppMiraBackTest.py

兩個版本共用同一個 fbp_params_history.json，
歷史紀錄可互通，切換啟動版本不會遺失紀錄。

================================================================================
13. 已知限制與後續擴充方向
================================================================================

【已知限制】
  1. 不含手續費與滑點
  2. 每次迭代調整「全部參數同一方向一步」，非逐參數最優化
  3. 出場邏輯簡單（反向訊號 OR FBP 穿越 50），未考慮時間止損
  4. 回測資料量受 DataFetcher limit=1000 限制
  5. MiraBackTest 回測引擎目前與 FBP 指標耦合

【後續可擴充方向】
  A. 手續費 / 滑點設定
  B. 網格搜索模式（暴力搜索小參數空間）
  C. Walk-Forward 測試（訓練集 / 測試集拆分）
  D. 多幣種同時回測比較表
  E. ATR 動態止損
  F. 回測引擎解耦：run_backtest(df, params, signal_fn) 接受訊號函式參數，
     讓引擎可服務任意指標
  G. 多層自動迭代（連續執行至收斂）
  H. 結果匯出 CSV / Excel

================================================================================
  文件版本：2.0（模組化重構版）
  最後更新：2025-05
  對應程式：AppMira.py + MiraBackTest.py
================================================================================
