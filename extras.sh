#!/bin/bash
# 每小時執行一次的兩件小事（由 launchd 執行）：
#   A. 每天晚上 20:00 以後，存一份 Open-Meteo「明後天」的逐時天氣預報（模型做真實預測要用）
#   B. 檢查台電「各機組過去發電量」有沒有月底更新，有就下載一份（只在有 history/ 資料夾的電腦做）
# 用法：./extras.sh 電腦名稱

NAME="${1:-$(hostname -s)}"
cd "$(dirname "$0")" || exit 1
mkdir -p logs
LOG="logs/extras.log"
now() { date '+%Y-%m-%d %H:%M:%S'; }

# ---------- A. 天氣預報 ----------
# 地點和 2017–2022 訓練用的歷史天氣相同：台南光電、彰化光電、彰化外海風場、台北
FDIR="data/$NAME/forecast"
today=$(date '+%Y-%m-%d')
ffile="$FDIR/$today.json"
if [ "$(date '+%H')" -ge 20 ] && [ ! -e "$ffile" ]; then
  mkdir -p "$FDIR"
  url="https://api.open-meteo.com/v1/forecast?latitude=23.00,24.05,24.15,25.03&longitude=120.20,120.45,120.05,121.56&hourly=temperature_2m,cloud_cover,shortwave_radiation,wind_speed_100m&timezone=Asia%2FTaipei&forecast_days=3"
  tmp=$(mktemp)
  if curl -sSfL --retry 2 --max-time 60 -o "$tmp" "$url" 2>>"$LOG" && jq -e 'length == 4' "$tmp" > /dev/null 2>&1; then
    mv "$tmp" "$ffile"
    echo "$(now) 存天氣預報 $ffile" >> "$LOG"
    git add "$FDIR"
    git commit -q -m "forecast($NAME): $today"
    git pull -q --rebase --autostash >> "$LOG" 2>&1 || git rebase --abort 2>/dev/null
    git push -q >> "$LOG" 2>&1 || echo "$(now) 推送失敗，下次再推" >> "$LOG"
  else
    rm -f "$tmp"
    echo "$(now) 天氣預報下載失敗" >> "$LOG"
  fi
fi

# ---------- B. 台電歷史資料月底更新 ----------
# 檔案約 190 MB，不進 git；只比對「最後修改時間」，有變才下載
HURL="https://service.taipower.com.tw/data/opendata/apply/file/d006010/001.json"
if [ -d history ]; then
  lm=$(curl -sIL --max-time 30 "$HURL" | tr -d '\r' | awk -F': ' 'tolower($1)=="last-modified"{print $2}' | tail -1)
  if [ -n "$lm" ] && [ "$lm" != "$(cat history/.taipower_last_modified 2>/dev/null)" ]; then
    tmp=$(mktemp)
    if curl -sSfL --max-time 900 -o "$tmp" "$HURL" 2>>"$LOG"; then
      range=$(head -c 300 "$tmp" | grep -o '"START_DATE":"[0-9-]*\|"END_DATE":"[0-9-]*' | cut -d'"' -f4 | cut -c1-7 | paste -sd_ -)
      out="history/taipower_units_${range:-$(date '+%Y%m%d')}.json"
      if [ -e "$out" ]; then rm -f "$tmp"; else mv "$tmp" "$out"; fi
      echo "$lm" > history/.taipower_last_modified
      echo "$(now) 台電歷史資料有更新，存成 $out" >> "$LOG"
    else
      rm -f "$tmp"
      echo "$(now) 台電歷史資料下載失敗" >> "$LOG"
    fi
  fi
fi
