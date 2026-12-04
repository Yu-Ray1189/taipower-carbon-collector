#!/bin/bash
# 抓一次台電「各機組發電量即時資訊」，依資料時間存檔，再推到 GitHub 備份。
# 由 launchd 每 5 分鐘執行一次；也可以自己在終端機打 ./collect.sh 電腦名稱 手動跑。
# 每台電腦存在自己的資料夾 data/電腦名稱/，多台電腦同時收也不會互相衝突。

URL="https://service.taipower.com.tw/data/opendata/apply/file/d006001/001.json"

NAME="${1:-$(hostname -s)}"   # 第一個參數是這台電腦的名稱，例如 ray-mac

cd "$(dirname "$0")" || exit 1
DIR="data/$NAME"
mkdir -p "$DIR" logs
LOG="logs/collect.log"
now() { date '+%Y-%m-%d %H:%M:%S'; }

# 1. 下載到暫存檔
tmp=$(mktemp) || { echo "$(now) 無法建立暫存檔：磁碟空間可能滿了" >> "$LOG"; exit 1; }
if ! curl -sSfL --retry 2 --retry-delay 10 --max-time 30 -o "$tmp" "$URL" 2>>"$LOG"; then
  echo "$(now) 下載失敗（可能沒網路）" >> "$LOG"
  rm -f "$tmp"; exit 1
fi

# 2. 去掉檔頭的 BOM，並檢查內容是正常的 JSON
LC_ALL=C sed -i '' $'1s/^\xEF\xBB\xBF//' "$tmp"
if ! jq -e '.DateTime and (.aaData | length > 0)' "$tmp" > /dev/null 2>&1; then
  echo "$(now) 內容不是正常的資料，略過" >> "$LOG"
  rm -f "$tmp"; exit 1
fi

# 3. 用資料裡的時間當檔名：data/ray-mac/2026-11-29/2026-11-29T21-50-00.json
ts=$(jq -r '.DateTime' "$tmp")
day=${ts:0:10}
file="$DIR/$day/$(echo "$ts" | tr ':' '-').json"
if [ -e "$file" ]; then
  rm -f "$tmp"; exit 0          # 這張快照已經存過了
fi
mkdir -p "$DIR/$day"
mv "$tmp" "$file"
echo "$ts,$(date '+%Y-%m-%dT%H:%M:%S')" >> "$DIR/fetch_log.csv"
echo "$(now) 存檔 $file" >> "$LOG"

# 4. commit 並推到 GitHub（沒網路推不上也沒關係，下次會一起推）
git add "$DIR"
git commit -q -m "data($NAME): $ts"
git pull -q --rebase --autostash >> "$LOG" 2>&1 || git rebase --abort 2>/dev/null
git push -q >> "$LOG" 2>&1 || echo "$(now) 推送失敗，下次再推" >> "$LOG"
