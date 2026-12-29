# 用「12 月真實資料＋前一晚存下的真實天氣預報」測試 05 訓練好的模型。
# 這才是真正的使用情境：前一天晚上，只用當時拿得到的資料，預測明天 24 小時。
# 執行：cd ~/taipower-carbon-collector && .venv/bin/python analysis/04_realtime_curve.py && .venv/bin/python analysis/06_realtime_test.py
# 需要：outputs/realtime_hourly_intensity.csv（04 產生）、models/model_bundle.pt（05 產生）、data/*/forecast/*.json
# 產出：outputs/realtime_test_results.csv、outputs/fig5_realtime_test.png

import glob
import json
import os
import numpy as np
import pandas as pd
import torch
from torch import nn
import matplotlib.pyplot as plt

plt.rcParams["font.family"] = ["Heiti TC", "Arial Unicode MS"]

# ---------------------------------------------------------------
# 第 1 段：12 月即時資料 → 一天一列、24 小時一欄
#   拿來當「昨天、前天」的日子：≥20 小時就可以，缺的小時用前後小時補（內插）
#   拿來「對答案」的日子：24 小時都要有
# ---------------------------------------------------------------
h = pd.read_csv("outputs/realtime_hourly_intensity.csv", index_col=0, parse_dates=True)
h["g"] = h["intensity"] * 1000
day_raw = h.pivot_table(index=h.index.normalize(), columns=h.index.hour, values="g").reindex(columns=range(24))
n_hours = day_raw.notna().sum(axis=1)
day_filled = day_raw.interpolate(axis=1, limit_direction="both")

# 缺很多小時的日子（例如 12/4 磁碟滿，缺了 8–12、14–15 點），直接內插會把中午的低谷抹平。
# 改用「前一天同一小時的形狀」來補，再用當天缺口兩側的真實數字校正高低：
#   補的值 = 前一天同小時 + 差距；差距 = 當天−前一天，在缺口兩側的真實小時之間線性內插
# 只用前一天（預測當晚拿得到的資料），不會偷看到未來。補過的日子會標記，結果另外列出。
MIN_HOURS_TO_PATCH = 12
n_lag = n_hours.copy()   # 當「昨天、前天」時看這個；補過的日子算齊全，但仍不能拿來對答案
patched_days = []
for d in day_raw.index:
    prev = d - pd.Timedelta(days=1)
    if 20 <= n_hours.get(d, 0) or n_hours.get(d, 0) < MIN_HOURS_TO_PATCH or n_hours.get(prev, 0) < 24:
        continue
    gap = (day_raw.loc[d] - day_raw.loc[prev]).interpolate(limit_direction="both")
    day_filled.loc[d] = day_raw.loc[d].fillna(day_raw.loc[prev] + gap)
    n_lag[d] = 24
    patched_days.append(d)
    print(f"  補資料：{d:%m/%d} 只有 {int(day_raw.loc[d].notna().sum())} 小時，缺的用前一天的形狀補上")

# ---------------------------------------------------------------
# 第 2 段：讀前一晚存的天氣預報，整理成和訓練時一樣的 96 個天氣數字
#   預報檔裡 4 個地點的順序：台南光電、彰化光電、彰化外海、台北（和歷史天氣相同）
# ---------------------------------------------------------------
def forecast_for(target, day_wanted=None):
    # 讀「target 前一晚」存的預報檔，取出 day_wanted 那天（預設就是 target）的 24 小時
    day_wanted = target if day_wanted is None else day_wanted
    saved_on = (target - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    files = glob.glob(f"data/*/forecast/{saved_on}.json")
    if not files:
        return None
    with open(files[0], encoding="utf-8") as f:
        loc = json.load(f)
    frames = []
    for site in loc:
        t = pd.DataFrame(site["hourly"])
        t["time"] = pd.to_datetime(t["time"])
        frames.append(t[t["time"].dt.normalize() == day_wanted].reset_index(drop=True))
    tainan, changhua, offshore, taipei = frames
    if len(tainan) != 24:
        return None
    feats = {}
    for hr in range(24):
        feats[f"sun_{hr}"] = (tainan.shortwave_radiation[hr] + changhua.shortwave_radiation[hr]) / 2
        feats[f"cloud_{hr}"] = (tainan.cloud_cover[hr] + changhua.cloud_cover[hr]) / 2
        feats[f"wind_{hr}"] = offshore.wind_speed_100m[hr]
        feats[f"temp_{hr}"] = taipei.temperature_2m[hr]
    return feats

# ---------------------------------------------------------------
# 第 3 段：找出可以測的日子，組出輸入（欄位順序要和訓練時完全一樣）
# ---------------------------------------------------------------
bundle = torch.load("models/model_bundle.pt", weights_only=False)
cols = bundle["columns"]

rows, rows_change, targets, skipped, used_patch = [], [], [], [], []
for d in day_raw.index:
    d1, d2 = d - pd.Timedelta(days=1), d - pd.Timedelta(days=2)
    why = []
    if n_hours.get(d, 0) < 24: why.append("當天不滿 24 小時")
    if n_lag.get(d1, 0) < 20: why.append("昨天不足 20 小時")
    if n_lag.get(d2, 0) < 20: why.append("前天不足 20 小時")
    wx = forecast_for(d)
    if wx is None: why.append("沒有前一晚的預報")
    if why:
        skipped.append((d.date(), "、".join(why)))
        continue
    x = {f"lag1_{hr}": day_filled.loc[d1, hr] for hr in range(24)}
    x.update({f"lag2_{hr}": day_filled.loc[d2, hr] for hr in range(24)})
    x.update(wx)
    x.update({f"dow_{k}": float(d.day_of_week == k) for k in range(7)})
    doy = 2 * np.pi * d.day_of_year / 365.25
    x.update({"doy_sin": np.sin(doy), "doy_cos": np.cos(doy)})
    # 「全變化量」模型的輸入：昨天−前天、明天天氣−今天天氣（今天的天氣取同一個預報檔裡的今天）
    wx_today = forecast_for(d, d1)
    xc = {f"d_lag_{hr}": day_filled.loc[d1, hr] - day_filled.loc[d2, hr] for hr in range(24)}
    xc.update({f"d_{k}": wx[k] - wx_today[k] for k in wx})
    xc.update({k: v for k, v in x.items() if k.startswith(("dow_", "doy_"))})
    rows.append(x)
    rows_change.append(xc)
    targets.append(d)
    if d1 in patched_days or d2 in patched_days:
        used_patch.append(d)

for d, why in skipped:
    print(f"  略過 {d}：{why}")
if not rows:
    raise SystemExit("還沒有可以測的日子。")
X = pd.DataFrame(rows, index=targets)[cols]
X_change = pd.DataFrame(rows_change, index=targets)[bundle["change_columns"]]
X_nw = X[bundle["nw_columns"]]   # 同樣輸入、拿掉天氣
actual = day_raw.loc[targets]
print(f"可以測的日子：{len(targets)} 天（{', '.join(f'{d:%m/%d}' + ('*' if d in used_patch else '') for d in targets)}）")
if used_patch:
    print("  * = 昨天或前天是補過的資料")
print()

# ---------------------------------------------------------------
# 第 4 段：四種預測 —— 抄昨天（B0）、線性迴歸＋天氣（B3）、AI 直接猜、AI 猜和昨天的差（各 5 個平均）
# ---------------------------------------------------------------
def make_model(n_in):   # 必須和 05 的結構一模一樣，才能載入權重
    return nn.Sequential(
        nn.Linear(n_in, 128), nn.ReLU(), nn.Dropout(0.1),
        nn.Linear(128, 128), nn.ReLU(), nn.Dropout(0.1),
        nn.Linear(128, 24),
    )

yesterday = X[[f"lag1_{hr}" for hr in range(24)]].values

def mlp_predict(states, X=X):
    out = []
    for st in states:
        m = make_model(X.shape[1])
        m.load_state_dict(st["weights"])
        m.eval()
        xt = torch.tensor(((X - st["x_mean"]) / st["x_std"]).values, dtype=torch.float32)
        with torch.no_grad():
            p = m(xt).numpy() * st["y_std"] + st["y_mean"]
        out.append(p + yesterday if st["delta"] else p)     # 猜差值的模型要加回昨天
    return pd.DataFrame(np.mean(out, axis=0), index=targets, columns=range(24))

pred = {
    "B0 抄昨天": pd.DataFrame(X[[f"lag1_{hr}" for hr in range(24)]].values, index=targets, columns=range(24)),
    "B3⁰ 線性迴歸（無天氣）": pd.DataFrame(bundle["ridge_noweather"].predict(X_nw), index=targets, columns=range(24)),
    "B3 線性迴歸＋天氣": pd.DataFrame(bundle["ridge"].predict(X), index=targets, columns=range(24)),
    "B3' 線性迴歸＋全變化量": pd.DataFrame(bundle["ridge_change"].predict(X_change), index=targets, columns=range(24)) + yesterday,
    "AI 無天氣": mlp_predict(bundle["mlp"]["無天氣"], X_nw),
    "AI 直接猜": mlp_predict(bundle["mlp"]["直接猜"]),
    "AI 猜差值": mlp_predict(bundle["mlp"]["猜差值"]),
    "AI 全變化量": mlp_predict(bundle["mlp"]["全變化量"], X_change),
}

# ---------------------------------------------------------------
# 第 5 段：評分
#   MAE：平均每小時猜錯幾 g/度
#   偏差：平均猜高（+）還是猜低（−）—— 用來看「2017–2022 訓練的模型，套到 2026 會不會整體偏掉」
#   最乾淨 3 小時命中率
# ---------------------------------------------------------------
def top3(a, g):
    return np.mean([len(set(a.loc[i].nsmallest(3).index) & set(g.loc[i].nsmallest(3).index)) / 3 for i in a.index])

def score(days):
    rows = []
    for name, p in pred.items():
        diff = p.loc[days] - actual.loc[days]
        rows.append({"方法": name, "MAE (g/度)": diff.abs().values.mean(), "偏差 (g/度)": diff.values.mean(),
                     "最乾淨3小時命中率": top3(actual.loc[days], p.loc[days])})
    return pd.DataFrame(rows).set_index("方法").round(3)

pd.set_option("display.width", 200)
clean_days = [d for d in targets if d not in used_patch]
result = score(targets)
print(f"【全部 {len(targets)} 天】")
print(result)
result.insert(0, "測試天數", len(targets))
result.to_csv("outputs/realtime_test_results.csv")
# 每天每個方法的平均誤差，給 08 比較方法之間的差距夠不夠穩
daily_mae = pd.DataFrame({name: (p - actual).abs().mean(axis=1) for name, p in pred.items()})
daily_mae.to_csv("outputs/realtime_test_daily_mae.csv", index_label="date")
if used_patch and clean_days:
    print(f"\n【只算沒用到補過資料的 {len(clean_days)} 天】（對照用，確認補資料沒有扭曲結論）")
    print(score(clean_days))

print("\n每天的情況（實際最乾淨 3 小時 vs 各方法挑的）：")
for d in targets:
    real = sorted(actual.loc[d].nsmallest(3).index)
    picks = "；".join(f"{n.split()[0]} {sorted(p.loc[d].nsmallest(3).index)}" for n, p in pred.items())
    print(f"  {d:%m/%d}：實際 {real}；{picks}")

# ---------------------------------------------------------------
# 第 6 段：畫圖 —— 每一天一小格：實際（黑）vs 各方法
# ---------------------------------------------------------------
n = len(targets)
ncol = 6
nrow = int(np.ceil(n / ncol))
fig, axes = plt.subplots(nrow, ncol, figsize=(3.2 * ncol, 2.9 * nrow), sharey=True, squeeze=False)
for ax in axes.flat[n:]:
    ax.axis("off")
colors = {"B0 抄昨天": "#9a9a95", "B3⁰ 線性迴歸（無天氣）": "#f6c2a8", "B3 線性迴歸＋天氣": "#eb6834", "B3' 線性迴歸＋全變化量": "#f2a37f", "AI 無天氣": "#c4dbf6", "AI 直接猜": "#86b6ef", "AI 猜差值": "#1c5cab", "AI 全變化量": "#0d366b"}
for ax, d in zip(axes.flat, targets):
    ax.plot(range(24), actual.loc[d], color="#222", linewidth=2.5, label="實際")
    for name, p in pred.items():
        ax.plot(range(24), p.loc[d], color=colors[name], linewidth=1.6, label=name)
    ax.set_title(f"{d:%m/%d}（{'一二三四五六日'[d.day_of_week]}）" + ("*" if d in used_patch else ""), loc="left", fontsize=12)
    ax.set_xticks(range(0, 24, 6))
    ax.grid(axis="y", color="#e5e5e2", linewidth=0.8)
    for side in ["top", "right"]:
        ax.spines[side].set_visible(False)
for row in axes:
    row[0].set_ylabel("g CO2e / 度")
handles, labels = axes[0][0].get_legend_handles_labels()
fig.legend(handles, labels, loc="upper right", ncol=5, frameon=False, fontsize=10)
fig.suptitle("12 月真實測試：前一晚用真實天氣預報預測隔天", x=0.01, ha="left", fontsize=13)
fig.tight_layout(rect=(0, 0, 1, 0.94))
fig.savefig("outputs/fig5_realtime_test.png", dpi=200)
print("\n圖已存到 outputs/fig5_realtime_test.png")
