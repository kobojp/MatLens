# MatLens 0.5.8 發行驗證

日期：2026-11-30。範圍：[T-020](../TASKS.md#t-020p1更換照片後不保留舊照片並清理工作目錄)。
使用者已確認功能測試正常並授權正式發布。狀態：已公開，公開下載與正常更新檢查驗證通過。

功能與異常處理證據見 [照片清理驗證](validation-photo-cleanup.md)。
本次版本由 `desktop/version.py` 統一為 0.5.8，資料相容版本保持 1，未更換發行公鑰。

## 檢查進度

- [x] Ruff、pytest 217 項、Vitest 73 項及正式前端 build 通過。
- [x] 既有簽章私鑰與內建公鑰匹配，未產生替代金鑰。
- [x] 正式安裝精靈、完整 ZIP、更新 ZIP 建置。
- [x] 原始碼與正式 EXE 自測及本次清理功能核對。
- [x] 0.5.7 公開基準簽章、套件及原版更新器驗證。
- [x] 已簽章 manifest 與本機四個附件稽核。
- [x] 舊安裝路徑與新 `MatLens/app` 路徑的隔離更新，備份與資料保留。
- [x] 隔離安裝、重裝、捷徑與解除安裝保留資料。
- [x] 原始碼推送、草稿附件與 tag／commit 核對。
- [x] 公開 latest 下載、簽章、SHA-256、版本及正常更新檢查。

## 本機結果

正式版本的原始碼及打包 EXE 自測均為 `ok=true`、版本 0.5.8，保存 1 案／3 張照片，
重新載入正確；兩份隔離資料樹均沒有殘留 `.staging` 或 `.matlens-history`。
完整測試也涵蓋更新啟動失敗回復與 SQLite WAL backup，資料及照片保留。

使用公開 v0.5.7 tag URL 下載並驗證既有簽章 manifest 及更新 ZIP，再安全解壓取得原版更新器。
基準更新器 SHA-256 為 `25a871723f75dd32dfa064566ebcf674dacf7b35ea62c8c6468de6fb896a5d0a`。
新舊兩種路徑均使用該原版 helper，`frozen_worker=true`、`old_worker_version_simulated=false`，
升級為 0.5.8 後啟動、資料庫保存、照片保存與更新前備份核對皆通過。

隔離安裝驗證確認：執行中阻擋安裝、線上更新鎖定、安裝／重裝、捷徑及解除安裝保留資料皆通過，
安裝後 EXE 的完整自測也通過。
Inno Setup 有部分驗證錯誤訊息缺少繁中翻譯、改用英文的編譯警告，建置成功，未影響安裝操作。

## 附件清單

| 檔案 | 位元組 | SHA-256 |
| --- | ---: | --- |
| `MatLens-Setup-0.5.8-x64.exe` | 36828345 | `478e377e5385972808e5bea14e7c20088283c2773f776d585b99687dd30bf2a3` |
| `MatLens-0.5.8-win-x64.zip` | 43928741 | `72c980a70aafcb081b0ce03c72c5673fa9ac1dd73f2e9ab907c84753f6d8f54f` |
| `MatLens-0.5.8-update-win-x64.zip` | 43927728 | `4013e55c01244bf0f43516fb45a66d039de5121d38c03a4a6fc31cd7307204bc` |
| `stable.json` | 2576 | `927103811c5a99cb2ebc996e6731e9a3cf30abfd42547ba04028d5aa17fec389` |

兩個 ZIP 的程式內容一致，安全 ZIP 檢查、敏感檔案排除、manifest 簽章及正式更新 URL 均通過。

## GitHub 發行

來源已推送至 main，Release tag `v0.5.8` 指向
`ed2b4e4ccc763d51edc01fbd2f31ead9191c2f28`。
草稿四個附件的名稱、大小與 GitHub 計算的 SHA-256 均與本機一致。
[Release v0.5.8](https://github.com/kobojp/MatLens/releases/tag/v0.5.8)
已於 2026-11-30 公開並設為 latest，GitHub API 的最新版與 tag commit 核對通過。
初次正常 latest 下載仍取得簽章有效的 0.5.7 快取，保留證據並等待更新；不改寫或重新發布附件。

後續正常 latest manifest 已為 0.5.8。完整 ZIP 公開下載完成後核對通過；更新 ZIP 的長連線停滯，
另以 curl 交叉下載收到部分資料但逾時，兩次未完成證據均保留。
改以不含 query、不帶登入資訊的相同正常 latest URL，使用 HTTP Range 分段續傳；
逐段核對 Content-Range 與長度，兩個尾端區段各逾時一次，有限重試後完成。
安裝精靈也從正常 latest URL 分段下載。完整組合後，四個附件的位元組與 SHA-256 均與本表一致。

最終檢查為 `ok=true`、`signature_verified=true`、`public_latest_download_verified=true`、
`updater_check_verified=true`；程式原有 `UpdateService.check()` 從正常更新網址讀到版本 0.5.8。
分段只調整驗證工具的下載方式，沒有改變程式更新流程、來源網址、公鑰、manifest 或公開附件。
最終證據保存在忽略的 `build/release-0.5.8-public-ranges-*/report.json`，首次快取與傳輸停滯證據亦保留。

## 範圍與限制

隔離測試使用新暫存資料與程序，不更新使用者的正式安裝，不刪除舊歷史照片。
升級測試的舊主程式為測試標記，原版舊更新器與新版實際 EXE 均有執行；
這不等同使用上一版完整主程式操作「按更新」UI，也不代表 UPD-001 的另一台電腦完成驗收。
預設網頁版 8000 埠受其他程式占用，已確認應用程式初始化及 8011 完整操作；
桌面版使用 loopback 隨機埠，與此環境占用分開判讀。
UPD-001 的另一台電腦驗收及外部剪貼簿既有缺口保持追蹤，不因本次發行而結案。

所有二進位、機器路徑、測試照片、資料庫與簽章檢查報告只留在忽略的 `build/release-0.5.8/`、`dist/`。
