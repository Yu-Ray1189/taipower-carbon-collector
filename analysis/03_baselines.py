# 比較基準（baseline）：用簡單方法預測「明天 24 小時的碳排強度」，看能猜多準。
# AI 模型之後要贏過這裡的分數才有意義。
# 執行：cd ~/taipower-carbon-collector && .venv/bin/python analysis/03_baselines.py
# 需要先跑過 02_carbon_curve.py（產生 outputs/hourly_intensity_2017_2022.csv）

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression

# ---------------------------------------------------------------
# 第 1 段：讀每小時碳排強度，排成「一天一列、24 個小時一欄」的表
#   之後每個預測都是「用前幾天的資料，猜下一整天的 24 個數字」
# ---------------------------------------------------------------
hourly = pd.read_csv("outputs/hourly_intensity_2017_2022.csv", parse_dates=["datetime"], index_col="datetime")
hourly["intensity_g"] = hourly["intensity"] * 1000          # 換成 g/度，數字比較好讀
hourly["date"] = hourly.index.normalize()
hourly["hour"] = hourly.index.hour

day = hourly.pivot_table(index="date", columns="hour", values="intensity_g")
day = day.asfreq("D")                                      # 補上缺的日期（整列是空的）
solar = hourly.pivot_table(index="date", columns="hour", values="solar_mwh").asfreq("D").sum(axis=1, min_count=1)

# ---------------------------------------------------------------
# 第 2 段：各種預測方法 —— 每一種都只用「預測當天以前」的資料
#   shift(k) = 往後挪 k 天，也就是「k 天前的那一列」
# ---------------------------------------------------------------
pred = {}
pred["B0 昨天同一小時"] = day.shift(1)
pred["B1 過去 7 天平均"] = sum(day.shift(k) for k in range(1, 8)) / 7
pred["B1' 過去 2 天平均"] = (day.shift(1) + day.shift(2)) / 2

# B2 線性迴歸：特徵 = 昨天、前天、7 天前同一小時的值 + 小時 + 星期幾
#   這裡要把表攤平回「一小時一列」，才能餵給迴歸
def make_features(lags):
    rows = []
    for k in lags:
        s = day.shift(k).stack(future_stack=True).rename(f"lag{k}")
        rows.append(s)
    X = pd.concat(rows, axis=1)
    X.index.names = ["date", "hour"]
    idx = X.index.to_frame(index=False)
    hour_dummies = pd.get_dummies(idx["hour"], prefix="h").astype(float)
    dow_dummies = pd.get_dummies(idx["date"].dt.day_of_week, prefix="dow").astype(float)
    return pd.concat([X.reset_index(drop=True), hour_dummies, dow_dummies], axis=1).set_index(X.index)

y_all = day.stack(future_stack=True)
y_all.index.names = ["date", "hour"]

# 切資料：按時間切，不打亂。2017–2020 訓練，2021/1–2022/6 測試
TRAIN_END = "2020-12-31"
TEST_START = "2021-01-01"

def linear_baseline(lags):
    X = make_features(lags)
    ok = X.notna().all(axis=1) & y_all.notna()
    dates = X.index.get_level_values("date")
    train = ok & (dates <= TRAIN_END)
    model = LinearRegression().fit(X[train], y_all[train])
    p = pd.Series(np.nan, index=X.index)
    p[ok] = model.predict(X[ok])
    return p.unstack("hour")

pred["B2 線性迴歸（昨天、前天、7 天前）"] = linear_baseline([1, 2, 7])
pred["B2' 線性迴歸（只用昨天、前天）"] = linear_baseline([1, 2])

# ---------------------------------------------------------------
# 第 3 段：評估（只看測試期，而且只看 24 小時都齊全、各方法都有預測的日子）
#   MAE：平均每小時猜錯幾 g/度
#   最乾淨 3 小時命中率：方法挑的最乾淨 3 小時，有幾個真的落在當天最乾淨的 3 小時
# ---------------------------------------------------------------
test_days = day.index[(day.index >= TEST_START)]
valid = day.loc[test_days].notna().all(axis=1)
for p in pred.values():
    valid &= p.loc[test_days].notna().all(axis=1)
test_days = test_days[valid.values]
print(f"測試期：{test_days.min().date()} ～ {test_days.max().date()}，共 {len(test_days)} 天")

# 陰天：每個月太陽能最少的 20% 日子（和 02 的定義一樣）
s = solar.loc[test_days]
cloudy = s <= s.groupby(s.index.month).transform(lambda x: x.quantile(0.2))

def top3_hit(actual, guess):
    hits = []
    for d in actual.index:
        a = set(actual.loc[d].nsmallest(3).index)
        g = set(guess.loc[d].nsmallest(3).index)
        hits.append(len(a & g) / 3)
    return np.mean(hits)

actual = day.loc[test_days]
rows = []
for name, p in pred.items():
    g = p.loc[test_days]
    err = (g - actual).abs()
    rows.append({
        "方法": name,
        "MAE 全部 (g/度)": err.values.mean(),
        "MAE 陰天 (g/度)": err[cloudy.values].values.mean(),
        "最乾淨3小時命中率": top3_hit(actual, g),
        "命中率 陰天": top3_hit(actual[cloudy.values], g[cloudy.values]),
    })
result = pd.DataFrame(rows).set_index("方法").round(3)
pd.set_option("display.width", 200)
print(result)
result.to_csv("outputs/baseline_results.csv")
