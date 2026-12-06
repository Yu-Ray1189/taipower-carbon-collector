# 回來時從這裡開始（2026-11-30 凌晨整理）

## 一直在背景跑的東西（筆電插電、不睡眠就好）

| 工作 | 頻率 | 存在哪 |
|---|---|---|
| 台電即時發電資料 `collect.sh` | 每 5 分鐘 | `data/ray-mac/日期/*.json`（推上 GitHub） |
| 隔天天氣預報 `extras.sh` | 每天 20:00 後一次 | `data/ray-mac/forecast/日期.json`（推上 GitHub） |
| 台電歷史資料月底更新 `extras.sh` | 每小時檢查 | `history/taipower_units_起_迄.json`（太大，不推） |

檢查有沒有在跑：

```bash
tail -3 ~/taipower-carbon-collector/logs/collect.log
tail -3 ~/taipower-carbon-collector/logs/extras.log
```

## 已經完成

1. `analysis/01_read_snapshot.py`：讀一筆快照（Python 練習）
2. `analysis/02_carbon_curve.py`：2017–2022 每小時碳排強度、圖 1–3、年平均
3. `analysis/03_baselines.py`：比較基準 B0/B1/B2 → 最好的平均誤差約 8.2 g/度；最乾淨 3 小時命中率約 75–80%，陰天約 60%
4. `outputs/查證紀錄.md`：官方係數、時間電價時段、冬天較乾淨的原因
5. `history/weather/weather_era5_2017_2022.csv`：4 個地點（台南光電、彰化光電、彰化外海、台北）每小時的氣溫、雲量、日照、100 m 風速，給模型訓練用
6. `analysis/04_realtime_curve.py`：12 月即時資料的碳排程式，已寫好測過
7. `analysis/05_model.py`（12/1）：PyTorch MLP，測試期 MAE 7.30（B2 是 8.17）、陰天 MAE 6.54（B2 是 9.96）、最乾淨 3 小時命中率 0.81。對照組 B3（線性迴歸＋同樣天氣輸入）7.42 → 進步大多來自「加天氣」，神經網路只多一點。天氣用 ERA5 觀測值，比真實預報樂觀。訓練約 15 秒、CodeCarbon 估計 0.02 g CO2e

## 已經決定

- 模型輸入改成「過去 1–2 天 + 隔天天氣 + 小時 + 星期幾」（比較基準顯示 7 天沒有比較好）
- 訓練用 ERA5「事後觀測天氣」代替預報；12 月真實預測用真正的預報（寫進限制）

## 回來時的下一步

1. 看 12 月資料：

   ```bash
   cd ~/taipower-carbon-collector && .venv/bin/python analysis/04_realtime_curve.py
   ```

   會印出每天收到幾小時；有齊全的日子就會畫出 `outputs/fig4_realtime_daily_curve.png`（現在 vs 2021 冬季）。
2. 用 12 月真實資料＋真實天氣預報測模型（需要把即時資料欄位對上 Zenodo 的格式）。
3. 12/3 課堂和組員對進度；組長記得寫信問助教書面報告格式。

## 12/6 更新：12 月真實測試（06_realtime_test.py）

- 只有 12/2、12/3 能測（12/4 磁碟滿缺資料，連帶 12/4–12/6 不能測）。
- 舊模型（直接猜）在 12 月整體猜太高約 +21 g/度，中午高約 +28：2017–2022 的中午沒有現在這麼乾淨，模型會「拉回老水準」。
- 改成「全變化量」模型（輸入：昨天−前天、明天天氣−今天天氣；答案：明天−昨天）後：
  - 2021–2022 測試期 MAE 6.80（全部方法最好；但陰天 8.30 比直接猜的 6.54 差）
  - 12 月 2 天 MAE 13.7，和抄昨天 13.8 差不多；12/2 中午偏差從 +28 降到 −4.5
  - 12/3 傍晚 17 點後突然下降約 40，所有方法都沒猜到（原因未查）
- 每天都要重跑：`.venv/bin/python analysis/04_realtime_curve.py && .venv/bin/python analysis/06_realtime_test.py`
