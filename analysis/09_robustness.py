# 兩個補充分析（書面報告用）：
#   A. 每天的碳排強度高低，中午和晚上各跟什麼有關？太陽還是風？
#   B. 換一套排放係數，「中午比較乾淨、差距比 2021 年大」還成立嗎？
# 執行：先跑 04，再跑 .venv/bin/python analysis/09_robustness.py
# 產出：outputs/sun_wind_effect.csv、outputs/gap_change_decomposition.csv、outputs/factor_sensitivity.csv

import numpy as np
import pandas as pd

BASE = {"coal": 820, "gas": 490, "oil": 650, "cogen": 650, "storage": 454, "nuclear": 12,
        "hydro": 24, "solar": 48, "wind": 12, "other": 230}

# ---------------------------------------------------------------
# 第 1 段：把歷史資料和 12 月資料整理成同一套燃料名稱，單位都是每小時平均 MW
# ---------------------------------------------------------------
raw = pd.read_csv("history/powerRatio_10min_2017Jan_2022Jun.csv", parse_dates=["datetime"], index_col="datetime")
raw.loc["2017-04-12", "wind"] = np.nan
raw["coGen"] = raw["coGen"].clip(lower=0)
raw = raw[raw.sum(axis=1) > 10000]
cnt = raw["coal"].resample("h").count()
raw = raw.resample("h").mean()[cnt >= 4]
old = pd.DataFrame({"coal": raw.coal + raw.ippCoal, "gas": raw.lng + raw.ippLng, "oil": raw.oil + raw.diesel,
                    "cogen": raw.coGen, "storage": raw.pumpGen, "nuclear": raw.nuclear, "hydro": raw.hydro,
                    "solar": raw.solar, "wind": raw.wind, "other": 0.0})

r = pd.read_csv("outputs/realtime_hourly_mix.csv", index_col=0, parse_dates=True)
GROUP = {"coal": ["燃煤", "民營電廠-燃煤"], "gas": ["燃氣", "民營電廠-燃氣"], "oil": ["燃料油", "輕油"], "cogen": ["汽電共生"],
         "storage": ["儲能"], "nuclear": ["核能"], "hydro": ["水力"], "solar": ["太陽能"], "wind": ["風力"], "other": ["其它再生能源"]}
new = pd.DataFrame({k: r.reindex(columns=v).fillna(0).sum(axis=1) for k, v in GROUP.items()})
full = pd.Series(new.index.normalize()).value_counts()
full = full[(full == 24) & (full.index.month == 12)].index
new = new[new.index.normalize().isin(full)]

def intensity(mix, f=BASE):
    return sum(mix[k].fillna(0) * f[k] for k in f) / mix.fillna(0).sum(axis=1)     # g/度

def at(mix, hr):                    # 取每天某一個鐘點，索引改成日期
    m = mix[mix.index.hour == hr]
    return m.set_index(m.index.normalize())

check = pd.read_csv("outputs/hourly_intensity_2017_2022.csv", index_col=0, parse_dates=True)["intensity"] * 1000
assert (intensity(old) - check).abs().max() < 0.5, "和 02 算的碳排強度對不起來"

# ---------------------------------------------------------------
# 第 2 段（A）：同一個月之內，每天的高低跟太陽、風的關係
#   先各自減掉「當月平均」，排除季節和逐年變化；再做迴歸：強度 ~ 太陽 + 風 + 總發電量
#   效果：多 1,000 MW 時，碳排強度變幾 g/度。R²：拿掉這個因素，能解釋的比例少多少
# ---------------------------------------------------------------
def r2_fit(X, y):
    A = np.column_stack([np.ones(len(X)), X])
    b = np.linalg.lstsq(A, y, rcond=None)[0]
    return b[1:], 1 - ((y - A @ b) ** 2).sum() / ((y - y.mean()) ** 2).sum()

def effects(mix, label):
    noon, eve = at(mix, 12), at(mix, 20)
    days = noon.index.intersection(eve.index)
    noon, eve = noon.loc[days], eve.loc[days]
    base = pd.DataFrame({"solar": noon.solar, "wind_noon": noon.wind, "wind_eve": eve.wind,
                         "load_noon": noon.sum(axis=1), "load_eve": eve.sum(axis=1),
                         "y_noon": intensity(noon), "y_eve": intensity(eve)}).dropna()
    base["y_gap"] = base.y_eve - base.y_noon
    d = base - base.groupby([base.index.year, base.index.month]).transform("mean")
    out = []
    for target, cols in [("中午 12 點", ["solar", "wind_noon", "load_noon"]), ("晚上 8 點", ["wind_eve", "load_eve"]),
                         ("晚上減中午", ["solar", "wind_noon", "wind_eve", "load_noon", "load_eve"])]:
        y = d[{"中午 12 點": "y_noon", "晚上 8 點": "y_eve", "晚上減中午": "y_gap"}[target]].values
        b, full_r2 = r2_fit(d[cols].values, y)
        for name, group in [("太陽能", ["solar"]), ("風力", ["wind_noon", "wind_eve"])]:
            g = [c for c in cols if c in group]
            if not g:
                continue
            rest = [c for c in cols if c not in g]
            drop = full_r2 - r2_fit(d[rest].values, y)[1]
            out.append((label, len(d), target, name, round(sum(b[cols.index(c)] for c in g) * 1000, 1), round(drop, 2), round(full_r2, 2)))
    return out

rows = effects(old, "2017–2022/6")
for yr in range(2017, 2022):
    rows += effects(old[old.index.year == yr], str(yr))
rows += effects(new, "2026/12")
eff = pd.DataFrame(rows, columns=["期間", "天數", "看哪個數字", "因素", "多 1000 MW 的影響 (g/度)", "獨自解釋的比例", "全部因素能解釋"])
eff.to_csv("outputs/sun_wind_effect.csv", index=False)
print(eff.to_string(index=False))

# ---------------------------------------------------------------
# 第 3 段（A）：12 月前段（1–8 日）到後段（9–21 日），差距變小是誰造成的？
#   做法：把後段的風（或太陽）換回前段的量，缺多少就用火力（燃煤＋燃氣，按當時比例）補，看差距變多少
# ---------------------------------------------------------------
early = new[new.index.day <= 8]
late = new[new.index.day >= 9]
mean_at = lambda mix, hr: at(mix, hr).mean().to_frame().T
E, L = {h: mean_at(early, h) for h in (12, 20)}, {h: mean_at(late, h) for h in (12, 20)}

def swap(mix, ref, fuels):
    m = mix.copy()
    for k in fuels:
        lack = m[k] - ref[k].values
        m[k] = ref[k].values
        thermal = m["coal"] + m["gas"]
        for t in ("coal", "gas"):
            m[t] = m[t] + lack * m[t] / thermal
    return m
gap = lambda d: float(intensity(d[20]).iloc[0] - intensity(d[12]).iloc[0])
steps = [("前段 12/1–8", E), ("後段 12/9–21", L)]
for name, fuels in [("後段，但太陽維持前段的量", ["solar"]), ("後段，但風維持前段的量", ["wind"]), ("後段，太陽和風都維持前段的量", ["solar", "wind"])]:
    steps.append((name, {h: swap(L[h], E[h], fuels) for h in (12, 20)}))
dec = pd.DataFrame([(n, round(float(intensity(d[12]).iloc[0])), round(float(intensity(d[20]).iloc[0])), round(gap(d))) for n, d in steps],
                   columns=["情況", "中午 12 點", "晚上 8 點", "差距"])
dec.to_csv("outputs/gap_change_decomposition.csv", index=False)
print("\n", dec.to_string(index=False))

# ---------------------------------------------------------------
# 第 4 段（B）：換係數重算
#   直接排放：IPCC AR5 附錄 III 的直接排放中位數（燃煤 760、複循環燃氣 370），再生能源與核能為 0
#   上下限：IPCC AR5 生命週期範圍（燃煤 740–910、燃氣 410–650）
# ---------------------------------------------------------------
CASES = {
    "原本（IPCC 生命週期中位數）": {},
    "只算直接排放": {"coal": 760, "gas": 370, "storage": 0, "nuclear": 0, "hydro": 0, "solar": 0, "wind": 0, "other": 0},
    "汽電共生當燃氣（490）": {"cogen": 490},
    "汽電共生當燃煤（820）": {"cogen": 820},
    "抽蓄與電池不重複計算（0）": {"storage": 0},
    "燃煤、燃氣取下限": {"coal": 740, "gas": 410},
    "燃煤、燃氣取上限": {"coal": 910, "gas": 650},
    "燃煤下限、燃氣上限": {"coal": 740, "gas": 650},
    "燃煤上限、燃氣下限": {"coal": 910, "gas": 410},
}
win = old[(old.index.year == 2021) & old.index.month.isin([12, 1, 2])]
rows = []
for name, change in CASES.items():
    f = {**BASE, **change}
    i, j = intensity(new, f), intensity(win, f)
    p, q = i.groupby(i.index.hour).mean(), j.groupby(j.index.hour).mean()
    g = at(i.to_frame("v"), 20).v - at(i.to_frame("v"), 12).v
    day, night = p[list(range(8, 18))].mean(), p[[22, 23, 0, 1, 2, 3, 4, 5]].mean()
    rows.append((name, round(p[12]), round(p[20]), round(g.mean()), round(q[20] - q[12]), round(g.mean() / (q[20] - q[12]), 2),
                 round(g.mean() / p[20] * 100), f"{(g > 0).sum()}/{len(g)}", round((night / day - 1) * 100), p.idxmin()))
sens = pd.DataFrame(rows, columns=["係數", "中午 12 點", "晚上 8 點", "差距", "2021 冬差距", "倍數", "差距占晚上 %", "晚上較髒的天數", "夜間型多 %", "最乾淨的鐘點"])
sens.to_csv("outputs/factor_sensitivity.csv", index=False)
print("\n", sens.to_string(index=False))
