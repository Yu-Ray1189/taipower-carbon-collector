import json
import pandas as pd

path = "data/ray-mac/2026-11-29/2026-11-29T22-00-00.json"

with open(path, encoding="utf-8") as f:
    snapshot = json.load(f)

print("資料時間：", snapshot["DateTime"])

df = pd.DataFrame(snapshot["aaData"])
print("總共幾列：", len(df))
print(df.head())

df = df[~df["機組名稱"].str.startswith("小計")]

df["發電量MW"] = pd.to_numeric(df["淨發電量(MW)"], errors="coerce")

by_fuel = df.groupby("機組類型")["發電量MW"].sum()
print(by_fuel.sort_values(ascending=False))
print("全台合計 MW：", by_fuel.sum())
