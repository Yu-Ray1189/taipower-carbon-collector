# 把所有方法的比賽結果畫成一張圖（給投影片用）
# 執行：cd ~/taipower-carbon-collector && .venv/bin/python analysis/07_summary_figure.py
# 需要：outputs/model_results.csv（05 產生）、outputs/realtime_test_results.csv（06 產生）
# 產出：outputs/fig6_model_comparison.png

import pandas as pd
import matplotlib.pyplot as plt

plt.rcParams["font.family"] = ["Heiti TC", "Arial Unicode MS"]

# ---------------------------------------------------------------
# 第 1 段：讀兩場考試的成績，把方法名字改短，並標上「哪一類方法」
#   類別決定顏色：不用學習的簡單方法（灰）、線性迴歸（橘）、神經網路（藍）
# ---------------------------------------------------------------
old = pd.read_csv("outputs/model_results.csv", index_col=0)["MAE 全部 (g/度)"]
dec_all = pd.read_csv("outputs/realtime_test_results.csv", index_col=0)
dec = dec_all["MAE (g/度)"]
n_days = int(dec_all["測試天數"].iloc[0])

# 原本的名字 → （圖上的短名字, 類別）
OLD_NAMES = {
    "B0 昨天同一小時": ("B0 抄昨天", "simple"),
    "B1 過去 7 天平均": ("B1 過去 7 天平均", "simple"),
    "B1' 過去 2 天平均": ("B1' 過去 2 天平均", "simple"),
    "B2 線性迴歸（昨天、前天、7 天前）": ("B2 線性迴歸（無天氣）", "linear"),
    "B2' 線性迴歸（只用昨天、前天）": ("B2' 線性迴歸（無天氣，2 天）", "linear"),
    "B3⁰ 線性迴歸（和 AI 同樣輸入，不含天氣）": ("B3⁰ 線性迴歸（無天氣）", "linear"),
    "B3 線性迴歸（和 AI 同樣輸入，含天氣）": ("B3 線性迴歸＋天氣", "linear"),
    "B3' 線性迴歸（輸入全用變化量，猜和昨天的差）": ("B3' 線性迴歸＋天氣・變化量", "linear"),
    "AI：MLP 不含天氣（昨天、前天、星期、季節）": ("AI 神經網路（無天氣）", "mlp"),
    "AI：MLP 直接猜（昨天、前天、天氣、星期、季節）": ("AI 神經網路＋天氣", "mlp"),
    "AI：MLP 猜和昨天的差（同樣輸入）": ("AI 神經網路＋天氣・猜差值", "mlp"),
    "AI：MLP 猜和昨天的差（輸入全用變化量）": ("AI 神經網路＋天氣・變化量", "mlp"),
}
DEC_NAMES = {
    "B0 抄昨天": ("B0 抄昨天", "simple"),
    "B3⁰ 線性迴歸（無天氣）": ("B3⁰ 線性迴歸（無天氣）", "linear"),
    "B3 線性迴歸＋天氣": ("B3 線性迴歸＋天氣", "linear"),
    "B3' 線性迴歸＋全變化量": ("B3' 線性迴歸＋天氣・變化量", "linear"),
    "AI 無天氣": ("AI 神經網路（無天氣）", "mlp"),
    "AI 直接猜": ("AI 神經網路＋天氣", "mlp"),
    "AI 猜差值": ("AI 神經網路＋天氣・猜差值", "mlp"),
    "AI 全變化量": ("AI 神經網路＋天氣・變化量", "mlp"),
}
COLORS = {"simple": "#8a8a85", "linear": "#eb6834", "mlp": "#1c5cab"}
LEGEND = {"simple": "簡單方法（不用學習）", "linear": "線性迴歸", "mlp": "神經網路（AI）"}

def tidy(series, names):
    t = pd.DataFrame([(names[k][0], names[k][1], v) for k, v in series.items() if k in names],
                     columns=["name", "kind", "mae"])
    return t.sort_values("mae", ascending=False)   # barh 由下往上畫，所以誤差大的排前面 → 最好的出現在最上面

# ---------------------------------------------------------------
# 第 2 段：畫兩張橫條圖並排：左邊舊測試期、右邊 12 月實測
# ---------------------------------------------------------------
fig, axes = plt.subplots(1, 2, figsize=(13, 5.6), gridspec_kw={"width_ratios": [10, 6]})
panels = [
    (axes[0], tidy(old, OLD_NAMES), "① 2021–2022 年：528 天\n天氣用事後觀測"),
    (axes[1], tidy(dec, DEC_NAMES), f"② 2026 年 12 月實測：{n_days} 天\n天氣用前一晚的真實預報"),
]
for ax, t, title in panels:
    y = range(len(t))
    ax.barh(y, t["mae"], color=[COLORS[k] for k in t["kind"]], height=0.62, edgecolor="white", linewidth=2)
    for yi, v in zip(y, t["mae"]):
        ax.text(v + t["mae"].max() * 0.01, yi, f"{v:.1f}", va="center", fontsize=10, color="#333")
    ax.set_yticks(list(y))
    ax.set_yticklabels(t["name"], fontsize=10.5, color="#222")
    ax.set_xlim(0, t["mae"].max() * 1.12)
    ax.set_xlabel("平均每小時猜錯幾 g CO2e/度（越短越好）", fontsize=10, color="#444")
    ax.set_title(title, loc="left", fontsize=11.5, color="#222")
    ax.grid(axis="x", color="#e5e5e2", linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)
    for side in ["top", "right", "left"]:
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#bbb")

handles = [plt.Rectangle((0, 0), 1, 1, color=COLORS[k]) for k in COLORS]
fig.legend(handles, LEGEND.values(), loc="upper right", ncol=3, frameon=False, fontsize=10.5)
fig.suptitle("誰最會預測明天的碳排強度？", x=0.01, ha="left", fontsize=14)
fig.text(0.01, 0.005, "兩場考試的天數與難度不同，左右兩邊的數字不能直接比大小；只比同一邊的排名。"
         ""
         f"　註：右邊只有 {n_days} 天，相差很小的方法不能分出高下。", fontsize=9, color="#666")
fig.tight_layout(rect=(0, 0.03, 1, 0.93))
fig.savefig("outputs/fig6_model_comparison.png", dpi=200)
print("圖已存到 outputs/fig6_model_comparison.png")
