# 一鍵看資料收集狀況（只讀，不會改任何東西）
# 執行：雙擊「檢查進度.command」，或 cd ~/taipower-carbon-collector && .venv/bin/python status.py

import glob
import os
import subprocess
from collections import defaultdict
from datetime import datetime, timedelta

os.chdir(os.path.dirname(os.path.abspath(__file__)))
now = datetime.now()
OK, BAD, WARN = "✅", "❌", "⚠️ "

def sh(cmd):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=20).stdout.strip()
    except Exception:
        return ""

print(f"=== 資料收集狀況　{now:%Y-%m-%d %H:%M} ===\n")

# ---------- 1. 這台電腦 ----------
batt = sh("pmset -g batt")
power = "插電" if "AC Power" in batt else "用電池"
pct = batt.split("\t")[-1].split(";")[0] if "\t" in batt else "?"
jobs = sh("launchctl list | grep tw.course")
free_gb = __import__("shutil").disk_usage(os.path.expanduser("~")).free / 1e9
print("【這台電腦】")
print(f"  {OK if free_gb >= 5 else (WARN if free_gb >= 1 else BAD)} 磁碟剩餘空間：{free_gb:.1f} GB" + ("" if free_gb >= 1 else "  ← 快滿了！滿了就收不到資料"))
print(f"  電源：{power}（{pct}）" + ("" if power == "插電" else f"  {WARN}用電池時閒置可能會睡著"))
for job, label in [("taipower-collector", "每 5 分鐘收台電資料"), ("taipower-extras", "每小時：天氣預報／歷史資料")]:
    print(f"  {OK if job in jobs else BAD} 背景工作：{label}")

# ---------- 2. 每台電腦、每天收到多少 ----------
# 檔名就是台電的時間，例如 2026-12-02T12-30-00.json；不用打開檔案
per_machine = defaultdict(lambda: defaultdict(set))   # 電腦 → 日期 → 時間點
all_times = defaultdict(set)                          # 日期 → 時間點（所有電腦合併）
latest = {}
for path in glob.glob("data/*/20*/*.json"):
    machine = path.split("/")[1]
    t = datetime.strptime(os.path.basename(path)[:-5], "%Y-%m-%dT%H-%M-%S")
    per_machine[machine][t.date()].add(t)
    all_times[t.date()].add(t)
    latest[machine] = max(latest.get(machine, t), t)

def usable_hours(times):
    count = defaultdict(int)
    for t in times:
        count[t.hour] += 1
    return sum(1 for c in count.values() if c >= 4)

print("\n【最新一筆】")
for m, t in sorted(latest.items()):
    gap = (now - t).total_seconds() / 60
    mark = OK if gap <= 25 else BAD
    print(f"  {mark} {m}：{t:%m/%d %H:%M}（{gap:.0f} 分鐘前）" + ("" if gap <= 25 else "  ← 停了，檢查是否睡著／沒網路"))

print("\n【每天的資料】（一天滿分 144 筆、24 小時；≥20 小時算齊全）")
print(f"  {'日期':<8}{'合併筆數':>8}{'可用小時':>8}  各電腦筆數")
full_dec = 0
for d in sorted(all_times)[-10:]:
    times = all_times[d]
    h = usable_hours(times)
    mark = OK if h >= 20 else (WARN if d == now.date() else BAD)
    if d == now.date():
        mark = "⏳"
    machines = "、".join(f"{m} {len(per_machine[m][d])}" for m in sorted(per_machine) if per_machine[m][d])
    print(f"  {mark} {d:%m/%d}  {len(times):>6}  {h:>8}    {machines}")
for d, times in all_times.items():
    if d.month == 12 and usable_hours(times) >= 20 and d != now.date():
        full_dec += 1
print(f"\n  12 月齊全的天數：{full_dec}（建模至少想要約 7 天）")

# ---------- 3. 最近的失敗 ----------
fails = []
if os.path.exists("logs/collect.log"):
    with open("logs/collect.log", encoding="utf-8") as f:
        for line in f:
            if "失敗" in line:
                try:
                    t = datetime.strptime(line[:19], "%Y-%m-%d %H:%M:%S")
                except ValueError:
                    continue
                if now - t < timedelta(hours=24):
                    fails.append(t)
print("\n【過去 24 小時】")
if fails:
    print(f"  {WARN}下載或推送失敗 {len(fails)} 次（{min(fails):%m/%d %H:%M} ～ {max(fails):%m/%d %H:%M}），多半是斷網")
else:
    print(f"  {OK} 沒有任何失敗")

# ---------- 4. 天氣預報 ----------
fc = sorted(glob.glob("data/*/forecast/*.json"))
days = sorted({os.path.basename(p)[:-5] for p in fc})
today = f"{now:%Y-%m-%d}"
print("\n【天氣預報】（每天 20:00 後存一份）")
print(f"  已存：{len(days)} 天，最近：{', '.join(d[5:] for d in days[-3:]) or '無'}")
if now.hour >= 21 and today not in days:
    print(f"  {BAD} 今天 21 點了還沒存到，檢查 logs/extras.log")
elif today in days:
    print(f"  {OK} 今天的已存")
else:
    print(f"  ⏳ 今天的還沒到時間")

# ---------- 5. GitHub 同步與組員 ----------
print("\n【GitHub】")
unpushed = sh("git rev-list --count @{u}..HEAD")
print(f"  {OK + ' 都已推上 GitHub' if unpushed == '0' else WARN + f'有 {unpushed} 個紀錄還沒推上去（網路恢復後會自動推）'}")
inv = sh("gh api repos/Yu-Ray1189/taipower-carbon-collector/invitations --jq '.[].invitee.login' 2>/dev/null")
others = sorted(m for m in per_machine if m != "ray-mac")
if inv:
    print(f"  {WARN}組員邀請還沒接受：{inv.replace(chr(10), '、')}")
print(f"  組員電腦：{'、'.join(others) if others else '還沒有組員的資料'}")
print()
