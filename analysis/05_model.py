# AI 模型（PyTorch 多層感知器 MLP）：預測「明天 24 小時的碳排強度」，和 03 的比較基準比分數。
# 執行：cd ~/taipower-carbon-collector && .venv/bin/python analysis/05_model.py
# 需要：outputs/hourly_intensity_2017_2022.csv（02 產生）、outputs/baseline_results.csv（03 產生）、
#       history/weather/weather_era5_2017_2022.csv（歷史天氣）
# 產出：outputs/model_results.csv、outputs/model_predictions_test.csv

import numpy as np
import pandas as pd
import torch
from torch import nn
from codecarbon import OfflineEmissionsTracker

# ---------------------------------------------------------------
# 第 1 段：讀資料，排成「一天一列」（和 03 一樣）
# ---------------------------------------------------------------
hourly = pd.read_csv("outputs/hourly_intensity_2017_2022.csv", parse_dates=["datetime"], index_col="datetime")
hourly["intensity_g"] = hourly["intensity"] * 1000
hourly["date"] = hourly.index.normalize()
hourly["hour"] = hourly.index.hour
day = hourly.pivot_table(index="date", columns="hour", values="intensity_g").asfreq("D")
solar = hourly.pivot_table(index="date", columns="hour", values="solar_mwh").asfreq("D").sum(axis=1, min_count=1)

# 天氣：挑 4 個和發電最有關的量，每個都有 24 小時
#   日照（台南＋彰化光電平均）→ 太陽能；雲量（同上）；彰化外海 100 m 風速 → 風電；台北氣溫 → 冷氣用電
w = pd.read_csv("history/weather/weather_era5_2017_2022.csv", parse_dates=["time"], index_col="time")
weather_vars = {
    "sun":   (w["tainan_solar_shortwave_radiation"] + w["changhua_solar_shortwave_radiation"]) / 2,
    "cloud": (w["tainan_solar_cloud_cover"] + w["changhua_solar_cloud_cover"]) / 2,
    "wind":  w["changhua_offshore_wind_speed_100m"],
    "temp":  w["taipei_temperature_2m"],
}
weather_day = []
for name, s in weather_vars.items():
    t = s.to_frame("v")
    t["date"], t["hour"] = t.index.normalize(), t.index.hour
    wd = t.pivot_table(index="date", columns="hour", values="v").asfreq("D")
    wd.columns = [f"{name}_{h}" for h in wd.columns]
    weather_day.append(wd)
weather_day = pd.concat(weather_day, axis=1).reindex(day.index)

# ---------------------------------------------------------------
# 第 2 段：組出輸入 X 和答案 y（每一列 = 預測某一天）
#   輸入：昨天 24 小時、前天 24 小時、當天的天氣 96 個、星期幾 7 個、一年中的第幾天（sin/cos 2 個）= 153 個數字
#   答案：當天 24 小時的碳排強度
# ---------------------------------------------------------------
lag1 = day.shift(1).add_prefix("lag1_")
lag2 = day.shift(2).add_prefix("lag2_")
dow = pd.get_dummies(day.index.day_of_week, prefix="dow").astype(float).set_index(day.index)
doy = 2 * np.pi * day.index.day_of_year / 365.25
season = pd.DataFrame({"doy_sin": np.sin(doy), "doy_cos": np.cos(doy)}, index=day.index)

X = pd.concat([lag1, lag2, weather_day, dow, season], axis=1)
# 對照用：完全一樣、只拿掉 96 個天氣數字（用來看「天氣」本身的效果）
X_nw = pd.concat([lag1, lag2, dow, season], axis=1)

# 第二套輸入「全部用變化量」：昨天比前天變多少、明天天氣比今天變多少
#   沒有任何「絕對水準」，模型就學不到「數字會回到 2017–2022 的老水準」這種習慣
wd_change = weather_day - weather_day.shift(1).values
X_change = pd.concat([
    pd.DataFrame(lag1.values - lag2.values, index=day.index, columns=[f"d_lag_{h}" for h in range(24)]),
    wd_change.add_prefix("d_"), dow, season,
], axis=1)
y = day
ok = X.notna().all(axis=1) & X_change.notna().all(axis=1) & y.notna().all(axis=1)

# 和 03 用同一批測試日：還要求「7 天前」也齊全（03 的 B1、B2 需要），這樣分數才能直接比
for k in range(1, 8):
    ok &= day.shift(k).notna().all(axis=1)

# 按時間切：2017–2019 訓練、2020 驗證（決定訓練幾輪）、2021/1 起測試
d = day.index
train_m = ok & (d <= "2019-12-31")
val_m   = ok & (d >= "2020-01-01") & (d <= "2020-12-31")
full_m  = ok & (d <= "2020-12-31")              # 最後用 2017–2020 全部重訓，和 03 的 B2 一樣
test_m  = ok & (d >= "2021-01-01")
print(f"訓練 {train_m.sum()} 天、驗證 {val_m.sum()} 天、測試 {test_m.sum()} 天，輸入 {X.shape[1]} 個數字")

# ---------------------------------------------------------------
# 第 3 段：模型與訓練
#   標準化：每個輸入減平均、除標準差（只用訓練資料算），神經網路比較好學
#   MLP：153 → 128 → 128 → 24，中間用 ReLU；dropout 防止死背
#   早停：驗證分數 30 輪沒進步就停，記住最好的輪數
# ---------------------------------------------------------------
def to_tensor(a):
    return torch.tensor(np.asarray(a, dtype=np.float32))

def make_model(n_in):
    return nn.Sequential(
        nn.Linear(n_in, 128), nn.ReLU(), nn.Dropout(0.1),
        nn.Linear(128, 128), nn.ReLU(), nn.Dropout(0.1),
        nn.Linear(128, 24),
    )

# 兩種「要猜什麼」：
#   直接猜：答案 = 明天的數字本身
#   猜差值：答案 = 明天 − 昨天（同一小時）。預測時再加回昨天。
#           好處：整體水準跟著昨天走，電網這幾年變乾淨了也不會被舊水準拖住
yesterday = pd.DataFrame(lag1.values, index=y.index, columns=y.columns)

def train(fit_mask, val_mask=None, epochs=300, seed=0, delta=False, X=X):
    torch.manual_seed(seed)
    base = yesterday if delta else 0 * yesterday          # 猜差值時要加回的「昨天」；直接猜時是 0
    target = y - base
    x_mean, x_std = X[fit_mask].mean(), X[fit_mask].std().replace(0, 1)
    y_mean, y_std = target[fit_mask].values.mean(), target[fit_mask].values.std()
    norm_x = lambda m: to_tensor((X[m] - x_mean) / x_std)
    xt, yt = norm_x(fit_mask), to_tensor((target[fit_mask] - y_mean) / y_std)

    model = make_model(X.shape[1])
    opt = torch.optim.Adam(model.parameters(), lr=1e-3, weight_decay=1e-4)
    best, best_epoch, wait = np.inf, epochs, 0
    for epoch in range(1, epochs + 1):
        model.train()
        for idx in torch.randperm(len(xt)).split(32):           # 一次餵 32 天
            opt.zero_grad()
            loss = nn.functional.l1_loss(model(xt[idx]), yt[idx])  # L1 = 直接優化 MAE
            loss.backward()
            opt.step()
        if val_mask is not None:
            model.eval()
            with torch.no_grad():
                pv = model(norm_x(val_mask)).numpy() * y_std + y_mean + base[val_mask].values
            mae = np.abs(pv - y[val_mask].values).mean()
            if mae < best:
                best, best_epoch, wait = mae, epoch, 0
            else:
                wait += 1
                if wait >= 30:
                    break

    def predict(m):
        model.eval()
        with torch.no_grad():
            return pd.DataFrame(model(norm_x(m)).numpy() * y_std + y_mean + base[m].values, index=y.index[m], columns=y.columns)
    state = {"weights": model.state_dict(), "x_mean": x_mean, "x_std": x_std, "y_mean": y_mean, "y_std": y_std, "delta": delta}
    return predict, best_epoch, best, state

SEEDS = [0, 1, 2, 3, 4]   # 訓練 5 個模型取平均，結果比較穩定
tracker = OfflineEmissionsTracker(country_iso_code="TWN", log_level="error", save_to_file=False)
tracker.start()

pred, states = {}, {}
MODES = [("無天氣", False, X_nw), ("直接猜", False, X), ("猜差值", True, X), ("全變化量", True, X_change)]
for mode, delta, Xm in MODES:
    preds, states[mode] = [], []
    for s in SEEDS:
        _, n_epochs, val_mae, _ = train(train_m, val_m, seed=s, delta=delta, X=Xm)              # 第一次：找最好的輪數
        predict, _, _, state = train(full_m, None, epochs=n_epochs, seed=s, delta=delta, X=Xm)  # 第二次：用 2017–2020 重訓
        preds.append(predict(test_m))
        states[mode].append(state)
        print(f"  [{mode}] 模型 {s}：訓練 {n_epochs} 輪，2020 驗證 MAE {val_mae:.2f}")
    pred[mode] = sum(preds) / len(preds)

kg = tracker.stop()
print(f"訓練耗電產生的碳排（CodeCarbon 估計）：約 {kg * 1000:.2f} g CO2e")

# ---------------------------------------------------------------
# 第 4 段：評估（和 03 完全一樣的指標）
# ---------------------------------------------------------------
actual = y[test_m]
s_test = solar[test_m]
cloudy = (s_test <= s_test.groupby(s_test.index.month).transform(lambda x: x.quantile(0.2))).values

def top3_hit(a, g):
    return np.mean([len(set(a.loc[i].nsmallest(3).index) & set(g.loc[i].nsmallest(3).index)) / 3 for i in a.index])

# 對照組 B3：線性迴歸，但給它「和 AI 一模一樣的輸入」（含天氣）
#   用途：分辨進步是來自「加了天氣」還是來自「用了神經網路」
from sklearn.linear_model import Ridge
lin = Ridge(alpha=1.0).fit(X[full_m], y[full_m])
lin_nw = Ridge(alpha=1.0).fit(X_nw[full_m], y[full_m])   # 同樣輸入但不含天氣
pred_lin_nw = pd.DataFrame(lin_nw.predict(X_nw[test_m]), index=y[test_m].index, columns=y.columns)
pred_lin = pd.DataFrame(lin.predict(X[test_m]), index=actual.index, columns=y.columns)

# 對照組 B3'：線性迴歸＋「全變化量」輸入（答案也是「明天 − 昨天」，最後加回昨天）
#   用途：分辨 2026 年變準是來自「神經網路」還是來自「改成變化量的輸入」
lin_change = Ridge(alpha=1.0).fit(X_change[full_m], (y - yesterday)[full_m])
pred_lin_change = pd.DataFrame(lin_change.predict(X_change[test_m]), index=actual.index, columns=y.columns) + yesterday[test_m].values

def score(name, p):
    err = (p - actual).abs()
    return {
        "方法": name,
        "MAE 全部 (g/度)": err.values.mean(),
        "MAE 陰天 (g/度)": err[cloudy].values.mean(),
        "最乾淨3小時命中率": top3_hit(actual, p),
        "命中率 陰天": top3_hit(actual[cloudy], p[cloudy]),
    }

mine = pd.DataFrame([
    score("B3⁰ 線性迴歸（和 AI 同樣輸入，不含天氣）", pred_lin_nw),
    score("B3 線性迴歸（和 AI 同樣輸入，含天氣）", pred_lin),
    score("B3' 線性迴歸（輸入全用變化量，猜和昨天的差）", pred_lin_change),
    score("AI：MLP 不含天氣（昨天、前天、星期、季節）", pred["無天氣"]),
    score("AI：MLP 直接猜（昨天、前天、天氣、星期、季節）", pred["直接猜"]),
    score("AI：MLP 猜和昨天的差（同樣輸入）", pred["猜差值"]),
    score("AI：MLP 猜和昨天的差（輸入全用變化量）", pred["全變化量"]),
]).set_index("方法")

base = pd.read_csv("outputs/baseline_results.csv", index_col="方法")
result = pd.concat([base, mine]).round(3)
pd.set_option("display.width", 200)
print(f"\n測試期：{actual.index.min().date()} ～ {actual.index.max().date()}，共 {len(actual)} 天（03 是 528 天）")
print(result)
result.to_csv("outputs/model_results.csv")
pred["猜差值"].to_csv("outputs/model_predictions_test.csv")

# 存下訓練好的模型，給 06（12 月真實預測）直接拿來用，不用重訓
import os
os.makedirs("models", exist_ok=True)
torch.save({"columns": list(X.columns), "change_columns": list(X_change.columns), "nw_columns": list(X_nw.columns), "ridge_noweather": lin_nw, "mlp": states, "ridge": lin, "ridge_change": lin_change},
           "models/model_bundle.pt")
print("模型已存到 models/model_bundle.pt")
