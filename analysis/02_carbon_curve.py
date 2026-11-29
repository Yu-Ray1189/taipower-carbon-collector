# 用 Zenodo 2017–2022/6 全台發電資料，算出每小時碳排強度，畫「一天的碳排曲線」。
# 執行：cd ~/taipower-carbon-collector && .venv/bin/python analysis/02_carbon_curve.py
# 產出：outputs/hourly_intensity_2017_2022.csv、outputs/annual_average.csv、outputs/fig_*.png

import os
import pandas as pd
import matplotlib.pyplot as plt

os.makedirs("outputs", exist_ok=True)
plt.rcParams["font.family"] = ["PingFang TC", "Heiti TC", "Arial Unicode MS"]  # 讓圖可以顯示中文

# ---------------------------------------------------------------
# 第 1 段：排放係數（IPCC AR5 生命週期中位數；燃油、抽蓄來自 Electricity Maps）
#          單位 g/kWh，數值剛好等於 kg/MWh
# ---------------------------------------------------------------
FACTOR = {
    "coal": 820, "ippCoal": 820,   # 燃煤（台電、民營）
    "lng": 490, "ippLng": 490,     # 燃氣（台電、民營）
    "oil": 650, "diesel": 650,     # 燃油、柴油
    "coGen": 650,                  # 汽電共生：多數燒煤或燃氣，取中間值（假設，寫進限制）
    "pumpGen": 454,                # 抽蓄發電：用別的時段的電抽水，係數反映「充電時的電網」
    "nuclear": 12,
    "hydro": 24,
    "solar": 48,
    "wind": 12,
}

# ---------------------------------------------------------------
# 第 2 段：讀資料、清理異常值
# ---------------------------------------------------------------
df = pd.read_csv("history/powerRatio_10min_2017Jan_2022Jun.csv", parse_dates=["datetime"])
df = df.set_index("datetime")

df.loc["2017-04-12", "wind"] = float("nan")   # 這天風力有 6 筆異常高值（>900 MW），當作缺值
df["coGen"] = df["coGen"].clip(lower=0)       # 有 17 筆負值，視為 0
df = df[df.sum(axis=1) > 10000]               # 全台合計不到 10 GW 的那筆是資料錯誤，丟掉

# ---------------------------------------------------------------
# 第 3 段：10 分鐘功率 (MW) → 每小時電量 (MWh)
#   完整的一小時有 6 筆：電量 = 6 筆 × 1/6 h = 6 筆的平均 MW × 1 h
#   用「平均」而不是「加總」，少一兩筆時才不會低估；少於 4 筆的小時直接丟掉
# ---------------------------------------------------------------
count = df["coal"].resample("h").count()
mwh = df.resample("h").mean()
mwh = mwh[count >= 4]

# ---------------------------------------------------------------
# 第 4 段：每小時排放與碳排強度
#   排放 (kg) = Σ 各燃料 MWh × 係數 (kg/MWh)
#   強度 (kg/度) = 排放 ÷ 總電量 ÷ 1000（MWh 換成度）
# ---------------------------------------------------------------
fuels = list(FACTOR.keys())
emission_kg = sum(mwh[f].fillna(0) * FACTOR[f] for f in fuels)
total_mwh = mwh[fuels].sum(axis=1)

hourly = pd.DataFrame({
    "total_mwh": total_mwh,
    "emission_kg": emission_kg,
    "intensity": emission_kg / total_mwh / 1000,   # kg CO2e / 度
    "solar_mwh": mwh["solar"],
})
hourly.to_csv("outputs/hourly_intensity_2017_2022.csv")
print("每小時資料筆數：", len(hourly))

# ---------------------------------------------------------------
# 第 5 段：年平均（電量加權）= 全年總排放 ÷ 全年總電量
# ---------------------------------------------------------------
year = hourly.index.year
annual = hourly.groupby(year).agg(emission_kg=("emission_kg", "sum"),
                                  total_mwh=("total_mwh", "sum"),
                                  hours=("intensity", "count"))
annual["weighted_avg"] = annual["emission_kg"] / annual["total_mwh"] / 1000
annual["simple_avg_wrong"] = hourly.groupby(year)["intensity"].mean()   # 錯誤示範：直接平均
print(annual[["hours", "weighted_avg", "simple_avg_wrong"]].round(3))
annual.to_csv("outputs/annual_average.csv")

# ---------------------------------------------------------------
# 第 6 段：畫圖用的小工具 —— 算「每個鐘點的平均強度」（0 點、1 點…23 點）
# ---------------------------------------------------------------
def daily_curve(sub):
    return sub.groupby(sub.index.hour)["intensity"].mean()

def style(ax, title):
    ax.set_title(title, loc="left", fontsize=13)
    ax.set_xlabel("時間（點）")
    ax.set_ylabel("碳排強度（kg CO2e / 度）")
    ax.set_xticks(range(0, 24, 3))
    ax.grid(axis="y", color="#e5e5e2", linewidth=0.8)
    for side in ["top", "right"]:
        ax.spines[side].set_visible(False)

BLUE, ORANGE = "#2a78d6", "#eb6834"

# 圖 1：2021 年夏天 vs 冬天
h21 = hourly[hourly.index.year == 2021]
summer = daily_curve(h21[h21.index.month.isin([6, 7, 8])])
winter = daily_curve(h21[h21.index.month.isin([12, 1, 2])])
fig, ax = plt.subplots(figsize=(8, 4.5))
ax.plot(summer.index, summer.values, color=ORANGE, linewidth=2, label="夏季（6–8 月）")
ax.plot(winter.index, winter.values, color=BLUE, linewidth=2, label="冬季（12–2 月）")
ax.text(23.3, summer.iloc[-1], "夏季", color="#333", va="center")
ax.text(23.3, winter.iloc[-1], "冬季", color="#333", va="center")
ax.legend(frameon=False, loc="lower left")
style(ax, "2021 年台灣電網一天的碳排曲線（平均）")
fig.tight_layout(); fig.savefig("outputs/fig1_summer_winter_2021.png", dpi=200)

# 圖 2：每年夏天的曲線 —— 太陽能變多，中午凹下去
#   2019 年 4/11–6/6 缺資料，4–6 月只剩約 3 週，代表性不夠，不畫
ramp = ["#b7d3f6", "#86b6ef", "#3987e5", "#1c5cab", "#0d366b"]
fig, ax = plt.subplots(figsize=(8, 4.5))
for color, y in zip(ramp, [2017, 2018, 2020, 2021, 2022]):
    hy = hourly[(hourly.index.year == y) & hourly.index.month.isin([4, 5, 6])]
    c = daily_curve(hy)
    ax.plot(c.index, c.values, color=color, linewidth=2, label=str(y))
ax.legend(frameon=False, title="年份（4–6 月；2019 缺資料未列）", loc="lower left", ncol=2)
style(ax, "太陽能愈多，中午的電愈乾淨（每年 4–6 月平均）")
fig.tight_layout(); fig.savefig("outputs/fig2_by_year_spring.png", dpi=200)

# 圖 3：晴天 vs 陰天（用當天太陽能發電量當代理指標）—— 2021 年 4–9 月
h = h21[h21.index.month.isin(range(4, 10))]
#   注意：要「每個月各自」挑最晴與最陰的 20%。如果整段一起挑，晴天會全落在 7–9 月、
#   陰天多在 4–6 月，比到的其實是季節差異（夏天熱、半夜冷氣用電多），不是晴陰差異。
solar_day = h["solar_mwh"].resample("D").sum()
month = solar_day.index.month
q80 = solar_day.groupby(month).transform(lambda x: x.quantile(0.8))
q20 = solar_day.groupby(month).transform(lambda x: x.quantile(0.2))
sunny_days = solar_day[solar_day >= q80].index
cloudy_days = solar_day[solar_day <= q20].index
sunny = daily_curve(h[h.index.normalize().isin(sunny_days)])
cloudy = daily_curve(h[h.index.normalize().isin(cloudy_days)])
fig, ax = plt.subplots(figsize=(8, 4.5))
ax.plot(sunny.index, sunny.values, color=ORANGE, linewidth=2, label="每月太陽能最多的 20% 日子（≈晴天）")
ax.plot(cloudy.index, cloudy.values, color=BLUE, linewidth=2, label="每月太陽能最少的 20% 日子（≈陰雨天）")
ax.legend(frameon=False, loc="lower left")
style(ax, "晴天與陰天的碳排曲線（2021 年 4–9 月）")
fig.tight_layout(); fig.savefig("outputs/fig3_sunny_cloudy_2021.png", dpi=200)

# 印出幾個簡報可能會用到的數字
for name, c in [("2021 夏季", summer), ("2021 冬季", winter), ("晴天", sunny), ("陰天", cloudy)]:
    print(f"{name}：最低 {c.min():.3f}（{c.idxmin()} 點）  最高 {c.max():.3f}（{c.idxmax()} 點）  差 {(1 - c.min() / c.max()) * 100:.1f}%")
