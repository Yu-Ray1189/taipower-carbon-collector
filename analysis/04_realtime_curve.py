# 用我們自己收集的台電即時資料（data/電腦名稱/日期/*.json），算 12 月每小時碳排強度與一天的曲線。
# 執行：cd ~/taipower-carbon-collector && git pull && .venv/bin/python analysis/04_realtime_curve.py
# 產出：outputs/realtime_hourly_intensity.csv、outputs/realtime_coverage.csv、outputs/fig4_realtime_daily_curve.png

import glob
import json
import os
import pandas as pd
import matplotlib.pyplot as plt

os.makedirs("outputs", exist_ok=True)

# 書面報告的資料截止日（含當天）。12/24 起筆電移動，資料斷斷續續，所以停在 12/23。
# 收集程式之後多收的資料不會改變報告數字；想用新資料時，改這一行再重跑 04、06、07、08。
LAST_DAY = "2026-12-23"
plt.rcParams["font.family"] = ["PingFang TC", "Heiti TC", "Arial Unicode MS"]

# ---------------------------------------------------------------
# 第 1 段：即時資料的「機組類型」→ 排放係數（g/kWh），和 02 用同一套
# ---------------------------------------------------------------
FACTOR = {
    "燃煤": 820, "民營電廠-燃煤": 820,
    "燃氣": 490, "民營電廠-燃氣": 490,
    "燃料油": 650, "輕油": 650,
    "汽電共生": 650,          # 假設，和 02 相同
    "儲能": 454,              # 抽蓄水力與電池放電：用 Electricity Maps 的抽蓄係數
    "核能": 12, "水力": 24, "太陽能": 48, "風力": 12,
    "其它再生能源": 230,       # 多為生質與廢棄物發電
}
# 「儲能負載」是抽水、充電在「用電」，不是發電，不算進來

# ---------------------------------------------------------------
# 第 2 段：讀所有電腦收的快照；同一個時間點只留一份（兩台電腦會互相補洞）
# ---------------------------------------------------------------
snapshots = {}
for path in sorted(glob.glob("data/*/20*/*.json")):
    if os.path.basename(os.path.dirname(path)) > LAST_DAY:   # 資料夾名稱就是日期
        continue
    with open(path, encoding="utf-8-sig") as f:   # utf-8-sig：檔頭有沒有 BOM 都能讀
        snap = json.load(f)
    snapshots.setdefault(snap["DateTime"], snap)       # 已經有這個時間點就跳過
print("不重複的快照數：", len(snapshots))

rows = []
unknown = set()
for ts, snap in snapshots.items():
    for unit in snap["aaData"]:
        name = unit["機組名稱"]
        kind = unit["機組類型"].split("(")[0].replace("</b>", "").strip()   # 去掉多餘的 HTML 標籤
        if name.startswith("小計") or kind == "儲能負載":
            continue
        mw = pd.to_numeric(unit["淨發電量(MW)"], errors="coerce")
        if pd.isna(mw):
            continue
        if kind not in FACTOR:
            unknown.add(kind)
            continue
        rows.append((ts, kind, max(mw, 0.0)))
if unknown:
    print("⚠️ 沒有排放係數、被略過的機組類型：", unknown)

df = pd.DataFrame(rows, columns=["time", "kind", "mw"])
df["time"] = pd.to_datetime(df["time"])
wide = df.pivot_table(index="time", columns="kind", values="mw", aggfunc="sum").fillna(0)

# ---------------------------------------------------------------
# 第 3 段：10 分鐘 → 每小時（和 02 一樣：取平均 × 1 小時；少於 4 筆的小時丟掉）
# ---------------------------------------------------------------
count = wide.resample("h").size()
mwh = wide.resample("h").mean()[count >= 4]

emission_kg = sum(mwh[k] * FACTOR[k] for k in mwh.columns)
total = mwh.sum(axis=1)
hourly = pd.DataFrame({
    "total_mwh": total,
    "emission_kg": emission_kg,
    "intensity": emission_kg / total / 1000,
    "solar_mwh": mwh.get("太陽能", 0),
    "snapshots": count[count >= 4],
})
hourly.to_csv("outputs/realtime_hourly_intensity.csv")
mwh.to_csv("outputs/realtime_hourly_mix.csv")   # 每小時各燃料發電量，給 09 用

# 每天收到幾個小時（缺的就是筆電睡著或沒網路的時段）
coverage = hourly.groupby(hourly.index.date).size().rename("有資料的小時數")
coverage.to_csv("outputs/realtime_coverage.csv")
print(coverage.to_string())

# 每日曲線只用 12 月、24 小時都有資料的日子，每個小時的平均才是同一批日子算出來的
full_days = [d for d in coverage.index if coverage[d] == 24 and d.month == 12]
print(f"12 月 24 小時都齊全的天數：{len(full_days)}")
if len(hourly):
    w = (hourly["emission_kg"].sum() / hourly["total_mwh"].sum()) / 1000
    print(f"目前所有小時的電量加權平均：{w:.3f} kg/度")

# ---------------------------------------------------------------
# 第 4 段：畫圖 —— 齊全的每一天一條細線，平均一條粗線；並和 2021 冬季（12–2 月）對照
# ---------------------------------------------------------------
if len(full_days) == 0:
    print("還沒有任何一天資料齊全，先不畫圖。")
else:
    fig, ax = plt.subplots(figsize=(8, 4.5))
    h = hourly[pd.Index(hourly.index.date).isin(full_days)]
    for d, g in h.groupby(h.index.date):
        g = g.set_index(g.index.hour)["intensity"].reindex(range(24))   # 缺的小時留空白，不要直接連線
        ax.plot(g.index, g.values, color="#b7d3f6", linewidth=1)
    mean = h.groupby(h.index.hour)["intensity"].mean().reindex(range(24))
    span = f"{min(full_days):%m/%d}–{max(full_days):%m/%d}" if len(full_days) > 1 else f"{min(full_days):%m/%d}"
    ax.plot(mean.index, mean.values, color="#2a78d6", linewidth=2.5, label=f"現在：{span}（{len(full_days)} 天平均）")

    old = pd.read_csv("outputs/hourly_intensity_2017_2022.csv", parse_dates=["datetime"], index_col="datetime")
    old = old[(old.index.year == 2021) & old.index.month.isin([12, 1, 2])]
    old_mean = old.groupby(old.index.hour)["intensity"].mean()
    ax.plot(old_mean.index, old_mean.values, color="#eb6834", linewidth=2, label="2021 年冬季（Zenodo）")

    ax.set_title("現在 vs 2021：太陽能變多後，一天的碳排曲線", loc="left", fontsize=13)
    ax.set_xlabel("時間（點）")
    ax.set_ylabel("碳排強度（kg CO2e / 度）")
    ax.set_xticks(range(0, 24, 3))
    ax.grid(axis="y", color="#e5e5e2", linewidth=0.8)
    for side in ["top", "right"]:
        ax.spines[side].set_visible(False)
    ax.legend(frameon=False, loc="lower left")
    fig.tight_layout()
    fig.savefig("outputs/fig4_realtime_daily_curve.png", dpi=200)
    print(f"現在：最低 {mean.min():.3f}（{mean.idxmin()} 點）、最高 {mean.max():.3f}（{mean.idxmax()} 點）、差 {(1 - mean.min() / mean.max()) * 100:.1f}%")
