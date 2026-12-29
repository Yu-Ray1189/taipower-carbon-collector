# 書面報告要用的 12 月數字，全部從這裡產生（不要手算、不要抄舊簡報）。
# 執行：先跑 04、06，再跑 .venv/bin/python analysis/08_report_numbers.py
# 產出：outputs/report_numbers.csv

import numpy as np
import pandas as pd

rows = []
def add(topic, item, value, unit=""):
    rows.append((topic, item, value, unit))
    print(f"[{topic}] {item}：{value} {unit}")

# ---------------------------------------------------------------
# 第 1 段：12 月每天 24 小時都齊全的日子 → 一天一列
# ---------------------------------------------------------------
h = pd.read_csv("outputs/realtime_hourly_intensity.csv", index_col=0, parse_dates=True)
h["g"] = h["intensity"] * 1000
P = h.pivot_table(index=h.index.normalize(), columns=h.index.hour, values="g").reindex(columns=range(24)).dropna()
P = P[P.index.month == 12]
p = P.mean()
gap = P[20] - P[12]

old = pd.read_csv("outputs/hourly_intensity_2017_2022.csv", parse_dates=["datetime"], index_col="datetime")
win = old[(old.index.year == 2021) & old.index.month.isin([12, 1, 2])]
w = win.groupby(win.index.hour)["intensity"].mean() * 1000
gap21 = w[20] - w[12]

rng = np.random.default_rng(0)
boot = [rng.choice(gap.values, len(gap)).mean() for _ in range(10000)]
lo, hi = np.percentile(boot, [2.5, 97.5])

add("Q1", "完整天數", len(P), "天")
add("Q1", "期間", f"{P.index.min():%m/%d}–{P.index.max():%m/%d}")
add("Q1", "全天平均", round(p.mean()), "g/度")
add("Q1", "最髒", f"{p.max():.0f}（{p.idxmax()} 點）", "g/度")
add("Q1", "最乾淨", f"{p.min():.0f}（{p.idxmin()} 點）", "g/度")
add("Q1", "最髒與最乾淨差距", round((p.max() - p.min()) / p.max() * 100, 1), "%")
add("Q1", "中午 12 點", round(p[12]), "g/度")
add("Q1", "晚上 8 點", round(p[20]), "g/度")
add("Q1", "晚上 8 點減中午", round(gap.mean()), "g/度")
add("Q1", "差距占晚上 8 點", round(gap.mean() / p[20] * 100), "%")
add("Q1", "差距的 95% 範圍", f"{lo:.0f}–{hi:.0f}", "g/度")
add("Q1", "單日差距最小與最大", f"{gap.min():.0f}–{gap.max():.0f}", "g/度")
add("Q1", "2021 冬季同樣差距", round(gap21), "g/度")
add("Q1", "差距是 2021 冬季的幾倍", round(gap.mean() / gap21, 1), "倍")
add("Q1", "最乾淨那一小時落在 10–14 點的天數", f"{P.idxmin(axis=1).between(10, 14).sum()}/{len(P)}", "天")

# ---------------------------------------------------------------
# 第 2 段：固定時段的命中率（用和模型一樣的測試日，才能互相比）
# ---------------------------------------------------------------
daily = pd.read_csv("outputs/realtime_test_daily_mae.csv", index_col=0, parse_dates=True)
def hit(hours):
    return np.mean([len(set(P.loc[d].nsmallest(3).index) & set(hours)) / 3 for d in daily.index])
add("Q2", "測試天數", len(daily), "天")
add("Q2", "固定猜 11、12、13 點命中率", round(hit([11, 12, 13]) * 100), "%")
add("Q2", "固定猜 10、11、12 點命中率", round(hit([10, 11, 12]) * 100), "%")

# 和最準的方法比，逐日相減後看 95% 範圍；範圍跨過 0 = 這幾天的資料分不出高下
best = daily.mean().idxmin()
add("Q2", "12 月誤差最小的方法", best)
for name in daily.columns.drop(best):
    d = (daily[name] - daily[best]).values
    b = [rng.choice(d, len(d)).mean() for _ in range(10000)]
    a, c = np.percentile(b, [2.5, 97.5])
    add("Q2", f"{name} 比它多錯", f"{d.mean():.1f}（95% 範圍 {a:.1f}～{c:.1f}，{'分得出' if a > 0 else '分不出高下'}）", "g/度")

# ---------------------------------------------------------------
# 第 3 段：組織與家電情境
# ---------------------------------------------------------------
day, night = p[list(range(8, 18))].mean(), p[[22, 23, 0, 1, 2, 3, 4, 5]].mean()
add("Q4", "白天型 8–17 點", round(day), "g/度")
add("Q4", "夜間型 22–5 點", round(night), "g/度")
add("Q4", "夜間型比白天型多", round((night / day - 1) * 100), "%")
for name, kwh in [("冷水洗衣", 0.09), ("溫水洗衣", 0.75), ("電熱烘衣", 2.25), ("Gogoro 兩顆電池", 3.48), ("電動車補電", 30)]:
    add("Q4", f"{name} {kwh} 度挪到中午少排", round(kwh * round(gap.mean())), "g")

pd.DataFrame(rows, columns=["段落", "項目", "數值", "單位"]).to_csv("outputs/report_numbers.csv", index=False)
print("\n已存到 outputs/report_numbers.csv")
