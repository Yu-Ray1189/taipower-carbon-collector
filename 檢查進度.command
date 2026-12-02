#!/bin/bash
# 雙擊這個檔案就會開終端機、顯示資料收集狀況
cd "$(dirname "$0")" && .venv/bin/python status.py
read -n 1 -s -r -p "按任意鍵關閉"
