> [English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Español](README.es.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [日本語](README.ja.md) | [Português](README.pt.md) | [한국어](README.ko.md) | [العربية](README.ar.md) | [Русский](README.ru.md) | [Italiano](README.it.md)

# Gerber 絲印位號 OCR 匯出

獨立程式視窗（不是瀏覽器）：匯入 RS-274X Gerber 後先確認板向、勾選圖層，再框選相同焊墊萃取座標，刪掉多餘拼板只留一塊，開啟「位號OCR即時校正」辨識絲印位號，最後匯出。左側圖層列、右側座標列，兩欄欄寬在載入時依內容撐開，預覽畫布依羽華 GerView 縮放/拖曳。

1. **檔案 → 開啟檔案**（RS-274X / `.gbx`，含無副檔名的 `to`/`ts`），確認正面/反面並勾選所需圖層
2. 在焊墊/鋼網層上**框選相同焊墊**萃取座標；框選一塊區域後用右鍵選單 **只保留選取拼板**，去掉其它拼板
3. **檔案 → 位號OCR** 開啟「位號OCR即時校正」：勾選 **自動標註** 掃描絲印（C63、U11…）並貼到元件上；取消勾選則只顯示圖形，點選後手動輸入位號。F1/F2 上一個/下一個
4. **檔案 → 匯出** CSV、Excel、位號圖 PDF

範例板（`111/`、`DS2L02196A/`、`灯板.gbx`）不在 Git 樹裡，見下方「參考資料 / 大檔案」的 `business-gerber-data.zip`。解壓到倉庫根目錄後，啟動視窗會自動載入 `DS2L02196A`。

## 範圍

只做四步：匯入 RS-274X Gerber 並確認板向/圖層 → 框選焊墊萃取座標並只留一塊 → 位號OCR即時校正（自動標註可開關）→ 匯出 CSV / Excel / 位號圖 PDF。

不包含 SMT 程式設計、MES、元件庫、飛達、機台教導、Yamaha/ODB/DXF/鑽孔/網表/CAM 層運算，以及網頁端。

## 安裝

```bash
sudo apt-get install -y tesseract-ocr
pip install -r requirements.txt
```

## 獨立程式視窗

```bash
python -m gerber_ocr
# 或
python -m gerber_ocr serve --samples .
```

視窗標題為 `Gerber 位号识别`：黑色 Gerber 畫布、洋紅焊墊、白絲印、全螢幕白十字（交點紅點）、左上 HUD（座標/縮放/**正片 負片**/**座標層**）。頂端選單為 **檔案 / 檢視 / 圖層 / 編輯 / 位號OCR**。檔案選單含開啟檔案 / 清空圖層 / 位號OCR / 匯出 / 到剪貼簿。**開啟檔案**彈出「檔案匯入」（RS-274X Gerber，可多選多層），匯入後只上圖層，不自動萃取座標、不自動跑 OCR。請先用檢視確認正面/反面，在左側勾選焊墊或鋼網層；圖層按右鍵可做**單層正片/負片、旋轉、鏡像、微移**。框選相同焊墊後按右鍵 **選焊墊萃取座標**，或用編輯選單 **選擇相同焊墊** / **圓形燈板** / **萃取斜角度相同焊墊座標1/2** / **旋轉圖層 90°** / **相同物料套用焊墊中心座標**。**選擇相同焊墊**依尺寸（W/H）擴展高亮，不會把整個框當成一顆封裝而丟掉大半焊墊；**圓形燈板**依羽華一鍵萃取所有角度燈珠（斜角度2）；圖層選單與右鍵可 **旋轉 90°**。座標出現後可按右鍵 **刪除選取元件**、**只保留選取拼板**、**裁層**、**拼板合成整板**。原點取選取焊墊 AABB 左下。**檔案 → 位號OCR** 開啟「位號OCR即時校正」：預設勾選自動標註，RapidOCR 掃描絲印並貼到元件上；取消勾選則只顯示圖形，點元件後在「位號」框輸入。F1/F2 切換上一個/下一個。結果寫到視窗右側座標列（位號 / X(mm) / Y(mm) / 旋轉 / 層），左側圖層列；兩欄欄寬在初始化時依表頭與儲存格內容測寬，並撐開左右邊欄直到文字完整可見（之後仍可手動拖欄寬）。底列相對座標 / 縮放 / 圖層名 / 狀態依視窗寬度分配，過長時縮短並用懸停提示顯示全文，避免互相覆蓋。**清空圖層**卸掉 Gerber、座標和預覽，畫布回到空白（不會留下匯入時那張底圖）。畫布縮放/拖曳跟羽華 GerView pcbImagePanel：滾輪立刻變換上一幀 1:1 向量，右鍵拖曳平移該幀，十字交點為紅點；元件框始終依世界座標疊在畫面上；閒置後再做抗鋸齒向量重繪。匯出先選面別（頂層 T / 底層 B），寫出 CSV / Excel / 位號圖 PDF。

本程式只有桌面視窗，沒有使用者面命令列批次處理。`python -m gerber_ocr` 即開啟視窗。

## 層名約定

| 角色 | 辨識線索 |
|------|----------|
| 絲印 | `SY`、`silk`、`gto`、`to`、`.gts` 阻焊筆畫（無 overlay 時） |
| 鋼網座標 | `SolderPaste`、`钢网`、`paste`、`gtp` |
| 焊墊/銅箔 | `TP`、`.gtl` / `.gbl` |

## 測試

```bash
python -m pytest tests -q
```

未下載業務 Gerber 時，依賴 `111/`、`DS2L02196A/`、`灯板.gbx` 的用例會 **skip**（不會讓 CI 變紅），skip 原因裡有下載指令。本機要跑完整板級測試：

```bash
gh release download refs-media --pattern 'yuhua-smt-install.zip' --dir .
gh release download refs-media --pattern 'business-gerber-data.zip' --dir .
unzip -o business-gerber-data.zip
python -m pytest tests -q
```

## 如何錄一段示範

1. 安裝依賴後，在倉庫根目錄啟動桌面視窗：
   ```bash
   python -m gerber_ocr serve --samples .
   ```
   啟動後若已解壓範例會自動載入 `DS2L02196A`（沒有該目錄時點「開啟」選 Gerber）。
2. 開始螢幕錄影（Windows：Win+G 或 OBS；macOS：Cmd+Shift+5；Linux：OBS / `ffmpeg -f x11grab`）。只錄程式視窗即可。
3. 依這個順序操作：
   - 滑鼠在黑畫布上移動，展示全螢幕十字和左上角即時座標、縮放；滾輪立刻放大上一幀向量（不是階梯 PNG）。
   - 匯入 Gerber 後確認板向、勾選焊墊層，框選焊墊萃取座標；需要時只保留選取的一塊拼板。
   - 開啟 **檔案 → 位號OCR**，勾選自動標註，右側座標列出現 C63、U11 等位號。
   - 點選單 **檔案 → 匯出**，面別選 `T`，確定後選一個空資料夾，產生 CSV / Excel / 位號圖 PDF。
   - （選用）點 **檢視 → 負片** / **正片** 切換極性，再 **檔案 → 開啟檔案** 換另一套範例。
4. 停止錄影。片長大約 45–90 秒足夠看清流程。

## 參考資料 / 大檔案

下列內容已移出 Git 樹，改放到私有預發布 [refs-media](https://github.com/DireSabbath/gerber-ocr-export/releases/tag/refs-media)（**不要**覆蓋已有標籤 `windows-portable`）。原 `yuhua-ref` 已併入該 Release 的 `yuhua-smt-install.zip`。測試與 CI **不需要**這些檔案；缺省時不要當成產品故障。

| 原路徑 | Release 資源 | 說明 |
|--------|----------------|------|
| `SMT生产管理系统/` | `smt-mes.zip` | 參考用 MES 安裝包（約 41MB exe + 卸載器）。**僅現場對照，不是產品。** 不要把破解/第三方安裝包打進可攜包或其它產品 Release。 |
| 原 `yuhua-ref` | `yuhua-smt-install.zip` | 羽華 SMT 快速程式設計系統 / GerView 安裝包（佈局與 Gerber 管線對照）。**不是產品，不要打進可攜包。** 含 SQL 設定，勿把 ini 提交進 Git。 |
| 從安裝包拆出的介面 | `yuhua-ui.zip` | GerView 視窗、標尺、工具列圖示、座標層顏色。**不是產品，不要打進可攜包。** 不含 SQL ini。對照風格用這個，不必解開整包。 |
| `demo.mp4` | `demo.mp4` | 示範錄影（約 12.5MB） |
| `video/`（28 個 `.mp4`，原 Git LFS） | `video.zip` | 參考示範影片合集（約 550MB） |
| `111/`、`DS2L02196A/`、`灯板.gbx` | `business-gerber-data.zip` | 業務 Gerber 資料（一個 zip，解壓回倉庫根目錄即可） |

下載（需能讀本私有倉）：

```bash
# 一次拉齐全部资源
gh release download refs-media --dir refs-media

# 或按文件名
gh release download refs-media --pattern 'smt-mes.zip' --dir .
gh release download refs-media --pattern 'yuhua-smt-install.zip' --dir .
gh release download refs-media --pattern 'yuhua-ui.zip' --dir .
gh release download refs-media --pattern 'demo.mp4' --dir .
gh release download refs-media --pattern 'video.zip' --dir .
gh release download refs-media --pattern 'business-gerber-data.zip' --dir .
```

`smt-mes.zip` 解壓後得到 `SMT生产管理系统/`；`video.zip` 解壓後得到 `video/*.mp4`；`business-gerber-data.zip` 解壓後得到 `111/`、`DS2L02196A/`、`灯板.gbx`。這些路徑已寫入 `.gitignore`，請勿再提交。清單與 SHA256 見同 Release 的 `MANIFEST.txt`。

本次**沒有改寫 Git 歷史**：舊提交裡仍有 LFS 指標和物件。複製當前 `main` 不再下載這些 blob；若要回收 GitHub LFS 配額，需要另做歷史清理。

## Windows 可攜包（無需安裝 Python）

把程式和 64 位元 Python、OCR 模型與 WinForms 圖紙視窗打進一個資料夾，拷到 Windows 10/11 即可雙擊執行。

在倉庫根目錄一條指令打包並覆蓋滾動預發布：

```bash
python pack/publish_rolling.py
```

**合進 `main` 之後就會重新發包**，只在雲端環境裡跑，不走 GitHub Actions。Cursor 代管的 Cloud Agent **不跑 `sessionStart`**，所以 `.cursor/hooks.json` 在 **`stop` 和 `afterAgentResponse`** 對照 **`origin/main`** 與當前滾動包 commit；main 上有未發布的產品改動時，鉤子自己在這台機器上跑 `python pack/publish_rolling.py --ref origin/main`（逾時 600 秒）。未合進 main 的功能分支不打包。同一 main commit 打過則跳過。打包日誌走 stderr，鉤子 stdout 只輸出 JSON。

得到 `dist/GerberOCR-windows/` 和 `dist/GerberOCR-windows.zip`，並上傳到 [windows-portable](https://github.com/DireSabbath/gerber-ocr-export/releases/tag/windows-portable) 覆蓋同名 zip。只建置不發布：

```bash
python pack/build_windows_portable.py
```

Windows 上解壓後雙擊 `GerberOCR.bat`。不要拆散 `runtime` 目錄。不需要預裝 Python、pip 或 Tesseract。頁面上下載 `GerberOCR-windows.zip` 即可。每次成功打包會覆蓋同一個檔案。
