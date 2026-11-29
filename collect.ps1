# Windows 版：抓一次台電「各機組發電量即時資訊」，依資料時間存檔，再推到 GitHub 備份。
# 由「工作排程器」每 5 分鐘執行一次。用法：collect.ps1 -Name 你的電腦名稱
param([string]$Name = $env:COMPUTERNAME)

$URL = "https://service.taipower.com.tw/data/opendata/apply/file/d006001/001.json"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$utf8 = New-Object System.Text.UTF8Encoding($false)   # 不帶 BOM 的 UTF-8

Set-Location $PSScriptRoot
$Dir = "data\$Name"
New-Item -ItemType Directory -Force -Path $Dir, "logs" | Out-Null
$Log = "logs\collect.log"
function Write-Log($msg) { Add-Content -Path $Log -Encoding UTF8 -Value "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $msg" }

# 1. 下載到暫存檔
$tmp = [System.IO.Path]::GetTempFileName()
try {
    Invoke-WebRequest -Uri $URL -OutFile $tmp -UseBasicParsing -TimeoutSec 30
} catch {
    Write-Log "下載失敗（可能沒網路）：$($_.Exception.Message)"
    Remove-Item $tmp -ErrorAction SilentlyContinue; exit 1
}

# 2. 讀進來（會自動去掉 BOM），檢查內容是正常的 JSON
$text = [System.IO.File]::ReadAllText($tmp, [System.Text.Encoding]::UTF8)
Remove-Item $tmp -ErrorAction SilentlyContinue
try { $json = $text | ConvertFrom-Json } catch { $json = $null }
if (-not $json -or -not $json.DateTime -or $json.aaData.Count -eq 0) {
    Write-Log "內容不是正常的資料，略過"; exit 1
}

# 3. 用資料裡的時間當檔名：data\電腦名稱\2026-11-29\2026-11-29T21-50-00.json
$ts  = [string]$json.DateTime
$day = $ts.Substring(0, 10)
$file = "$Dir\$day\$($ts.Replace(':', '-')).json"
if (Test-Path $file) { exit 0 }      # 這張快照已經存過了
New-Item -ItemType Directory -Force -Path "$Dir\$day" | Out-Null
[System.IO.File]::WriteAllText((Join-Path $PSScriptRoot $file), $text, $utf8)
Add-Content -Path "$Dir\fetch_log.csv" -Encoding ASCII -Value "$ts,$(Get-Date -Format 'yyyy-MM-ddTHH:mm:ss')"
Write-Log "存檔 $file"

# 4. commit 並推到 GitHub（沒網路推不上也沒關係，下次會一起推）
git add $Dir
git commit -q -m "data($Name): $ts"
git pull -q --rebase 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) { git rebase --abort 2>&1 | Out-Null }
git push -q 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Log "推送失敗，下次再推" }
