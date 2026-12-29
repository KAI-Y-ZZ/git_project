# 影音下載與影像分析器（MediaDownloader v2.0.0）

> 期末專題作業 — 類型 (2)：影像、與電腦視覺程式（Python 實作）  
> **作者**：資傳2　414040476　陳凱宥（單人組）  
> **GitHub Repository**：[https://github.com/KAI-Y-ZZ/git_project](https://github.com/KAI-Y-ZZ/git_project)（Public）

---

## (a) 專題簡介、使用套件與操作說明

### 專題簡介
本專題整合「多媒體影音下載／轉檔工具」與「OpenCV 影像處理與電腦視覺分析」兩大模組，打造一套可直接於 Windows 桌面執行的整合式應用程式（GUI）。使用者不僅能透過 `yt-dlp` 與 Playwright 下載或擷取常見平台影音並以 FFmpeg 轉檔，更能直接將下載後的影片或本機圖片送入**影像分析 / CV** 分頁，進行即時濾鏡處理、影片關鍵影格擷取、九宮格總覽產生、人臉偵測、清晰度評估與主色調分析。

### 核心功能
1. **影音下載與佇列管理（MediaDownloader 核心）**
   - 支援 YouTube、Bilibili、X/Twitter、Instagram、Facebook、Threads、TikTok 等常見平台連結
   - 格式與畫質選項：MP4（最高畫質 / 1080p / 720p / 480p / 360p）、MP3（320k / 192k / 128k）、GIF 動圖、僅封面縮圖、僅字幕（SRT）
   - 下載前預覽（縮圖、標題、頻道、片長）、播放清單勾選、剪貼簿自動偵測、片段裁切與速度限制
   - 多執行緒下載佇列（1–3 並行）、即時進度條、速度／ETA 顯示、失敗重試、本機歷史紀錄與搜尋篩選
2. **影像處理與電腦視覺分析（新增 OpenCV / NumPy 模組）**
   - **支援圖片與影片雙來源**：可直接開啟 PNG / JPG / WEBP / BMP，或載入 MP4 / MOV / MKV / WEBM / AVI 並拖動時間軸擷取任意關鍵影格；也可從「下載佇列／歷史紀錄」一鍵送入分析
   - **7 種即時濾鏡與色彩調整**：原圖、灰階化、高斯模糊（可調核大小）、Canny 邊緣偵測（可調高低閾值）、銳化強化、自適應二值化、復古懷舊（Sepia），並提供亮度、對比度與飽和度微調
   - **電腦視覺特徵與品質評估**：
     - **Haar Cascade 人臉偵測**：自動標註正面人臉方框並統計人數
     - **清晰度量化（Laplacian Variance）**：判斷影像是否清晰／普通／略模糊
     - **K-Means 主色調擷取（k=5）**：自動提取前五大代表色、HEX 色碼與佔比
     - **RGB 色彩直方圖**：即時繪製 R/G/B 通道像素分佈
   - **報表級匯出**：儲存處理後圖片、匯出「原圖 vs 處理後」並排對比圖、產生影片九宮格關鍵影格總覽（Storyboard）
3. **本機轉檔、影片裁切與帳號登入中心**
   - 透過本機 FFmpeg 進行 **影片片段簡單裁切**（支援起始／結束時間輸入與互動滑桿、快速串流複製與精準重新編碼兩種模式），也可將指定片段或完整檔案轉為 MP3 / GIF / 壓縮 MP4
   - 透過 Playwright 獨立設定檔管理登入 Cookie（避開新版瀏覽器 Cookie 加密限制）

### 使用套件與環境
- **Python 3.11+**
- `customtkinter >= 5.2.2`：現代化桌面 GUI 框架（支援淺色／深色模式與字體縮放）
- `opencv-python >= 4.8.0`：影像濾鏡、Canny 邊緣偵測、Laplacian 清晰度、Haar 人臉偵測、K-Means 主色調、影片影格讀取
- `numpy >= 1.24.0`：矩陣運算、色彩轉換與 Unicode 檔案讀寫緩衝
- `pillow >= 10.0.0`：圖片縮放、GUI 影像顯示與中文文字渲染（對比圖／九宮格標題）
- `yt-dlp >= 2024.0.0`：影音連結解析與下載核心
- `requests >= 2.31.0`：縮圖載入與直接媒體串流下載
- `playwright`（選用）：Threads 與登入型網站 Cookie 協助
- `pyinstaller >= 6.0.0`（選用）：打包 Windows 免安裝版與安裝包
- **FFmpeg**（選用但建議）：MP3 轉檔、1080p 以上合併、GIF 產生與片段裁切（請自行放置於 `vendor/ffmpeg/bin/` 或加入系統 `PATH`）

### 安裝與執行方式
```powershell
# 1. 安裝相依套件
pip install -r requirements.txt

# 2. （選用）重新產生程式圖示
python scripts\generate_icon.py

# 3. 啟動桌面應用程式
python app\main.py
```

### 基本操作流程（影像分析 / CV）
1. 啟動程式後，點選左側導覽列的 **「影像分析 / CV」**（或在歷史紀錄／下載佇列中點擊已完成影片旁的 **「影像分析」** 按鈕）。
2. 點選上方 **「開啟圖片」** 或 **「從影片擷取影格」**；若載入影片，可拖動時間軸預覽任意時間點畫面。
3. 在右側控制面板切換濾鏡、開啟 **「啟用人臉偵測 (Haar)」**，或微調亮度／對比度／飽和度／模糊強度／Canny 閾值，畫面會即時更新並顯示 RGB 直方圖。
4. 下方分析區會非同步顯示解析度、比例、平均亮度、對比度、清晰度分數、偵測人臉數與前 5 大主色調。
5. 完成後可點選 **「儲存處理後圖片」**、**「匯出前後對比圖」** 或（影片模式）**「匯出九宮格總覽」**。

---

## (b) 版本管控說明（Git 與 GitHub）

### Git 與 GitHub 運用方式
本專題於本機建立 `git_local` 工作目錄作為 Git 儲存庫，並與 GitHub 上公開（Public）的 `git_project` Repository 連線。透過分階段、有意義的 commit 記錄，清楚追蹤每個功能模組從初始化、核心引擎建置、視覺演算法擴充、缺陷修正到文件完善的完整演進歷程，方便隨時回溯修改原因或進行版本比較。

### 檔案追蹤與 `.gitignore` 策略
| 類別 | 處理方式 | 說明 |
| :--- | :--- | :--- |
| 程式碼 (`app/*.py`, `app/ui/*.py`) | **追蹤** | 所有核心邏輯、下載引擎、影像分析演算法與 GUI 程式碼 |
| 靜態資源與圖示 (`assets/`) | **追蹤** | 程式圖示 `app.ico`、`app.png` 與來源圖 `icon_source.jpg` |
| 建置腳本 (`scripts/`, `*.spec`) | **追蹤** | 圖示產生、PyInstaller 打包與 Inno Setup 設定腳本 |
| 專案文件 (`README.md`, `requirements.txt`, `.gitignore`) | **追蹤** | 說明文件、相依套件清單與忽略規則 |
| 打包輸出 (`build/`, `dist/`) | **忽略** | 可由腳本重新產生，且體積龐大 |
| 外部執行檔 (`vendor/`, `ffmpeg/`) | **忽略** | 避免大型二進位檔佔用 Repository 空間 |
| 測試影音檔 (`video/`, `*.mp4`, `*.mp3`, `*.gif`) | **忽略** | 個人下載與測試媒體，避免版權與容量問題 |
| 機密與本機設定 (`cookies.txt`, `auto_cookies.txt`, `settings.json`, `history.json`, `threads_profile/`) | **忽略** | 避免個人帳號登入憑證或瀏覽紀錄誤上傳至公開儲存庫 |
| 快取與 IDE 設定 (`__pycache__/`, `*.pyc`, `.vscode/`) | **忽略** | 保持 Git 歷史乾淨、減少無意義差異 |

### 版本變化歷程
| 版本 | 主要變更內容 |
| :--- | :--- |
| `v1.0.0` | 建立基礎架構：設定檔、JSON 儲存、yt-dlp 下載佇列與 CustomTkinter 主視窗，並完成初版 PyInstaller 打包腳本 |
| `v1.1.0` | 導入 FFmpeg 9.1；新增字幕（SRT）、內嵌封面、多工佇列（1–3 並行）、失敗重試、自訂檔名模板、歷史搜尋篩選與 `yt-dlp` 版本檢查 |
| `v1.2.0` | 強化日常操作體驗：首次啟動選擇資料夾並自動建立 `mp4/`、`mp3/` 子資料夾、MP4/MP3 單選或複選、剪貼簿自動偵測、15+ 種英文錯誤中文化、完成通知、大字模式、桌面捷徑、重複下載提醒、播放清單子資料夾與片段下載 |
| `v1.3.0` | 補強穩定性：關閉視窗詢問「縮小繼續下載 / 完全關閉」、單一實例防重複開啟（Windows Mutex）、進度更新節流（0.15s）、下載防休眠與磁碟空間不足提醒 |
| `v1.4.0` | 實測各大需登入平台並突破 Chrome/Edge Cookie 加密限制；新增 Playwright 獨立設定檔「帳號登入中心」、Threads 擷取與 GIF 動圖輸出（`gif/`），修正 Instagram 錯誤翻譯誤判 |
| `v1.5.0` | 新增本機 FFmpeg 轉檔分頁、GIF 畫質預設、僅抓封面／僅抓字幕、佇列「全部取消」與重開續存 `pending_queue.json`、下載限速與一鍵「轉 GIF」按鈕，並修復實戰除錯抓到的 4 項關鍵缺陷 |
| `v2.0.0` | 整合 OpenCV **影像處理與電腦視覺分析模組**（`app/vision.py`、`app/ui/vision_page.py`）與 **簡單影片裁切**（快速 `-c copy` / 精準 `libx264` + 起始／結束滑桿）；完成自我 Code Review 修正與 GitHub `git_project` 版控同步 |

---

## (c) 開發除錯歷程與自我 Code Review

本專題從 `v1.0.0` 迭代至 `v2.0.0` 期間，每次實測遇到問題時都先透過 **錯誤日誌、`ffprobe` 與 Playwright 追蹤** 定位根本原因，再進行針對性修正與驗證。

### 實戰除錯紀錄（問題現象 → 原因定位 → 修正方式 → 驗證結果）

| # | 問題現象 | 原因定位 | 修正方式 | 驗證結果 |
| :--- | :--- | :--- | :--- | :--- |
| 1 | `yt-dlp` 無法直接讀取 Chrome / Edge 登入狀態 | 實測遭遇 Chrome 執行中鎖定資料庫（`Could not copy Chrome cookie database`）與 Edge Windows App-Bound Cookie 加密（`Failed to decrypt with DPAPI`） | 在 [app/threads_extractor.py](app/threads_extractor.py) 改用 Playwright 啟動獨立瀏覽器設定檔作為「帳號登入中心」，關閉視窗自動匯出 Netscape 格式 `auto_cookies.txt` 給 `yt-dlp` 使用 | 可順利維持登入狀態並支援 Threads / IG / YouTube / B站 / X / FB，且不影響日常瀏覽器 |
| 2 | 下載到的 Threads MP4 檔案無法播放 | 以 `ffprobe` 檢查檔頭發現檔案從 `moof` 區塊開始，缺少 `ftyp`/`moov`（`error reading header`）；原因為 Meta CDN 採用 DASH 分段載入（網址帶 `bytestart`/`byteend`），攔截到不完整的單一片段 | 新增 `_strip_byte_range()` 移除 Meta CDN 網址上的 `bytestart` 與 `byteend` 查詢參數，直接請求完整 MP4 檔案 | `ffprobe` 驗證取得完整 `ftypmp41` / H.264 MP4，可正常播放與轉成 GIF |
| 3 | 同時勾選 MP4 與 MP3 下載 Threads 時崩潰（`exitCode=21`） | 檢查 `history.json` 錯誤紀錄後發現，兩個背景下載執行緒同時啟動並鎖定同一個 `threads_profile` 瀏覽器設定檔目錄，導致後者遭強制關閉 | 在 `threads_extractor.py` 加入全域執行緒鎖 `_PROFILE_LOCK`，讓存取登入設定檔的任務依序排隊執行 | 同時勾選多格式下載時不再發生瀏覽器衝突 |
| 4 | Threads 無聲短片勾選 MP3 時轉檔失敗 | FFmpeg 遇到無音軌的短片／動圖回報錯誤退出，原本僅顯示艱澀的錯誤碼 | 在 [app/downloader.py](app/downloader.py) 新增 `_has_audio_stream()`，轉 MP3 前先以 `ffprobe` 檢測音軌，無音軌時主動刪除暫存檔並提示清楚中文訊息 | 無聲影片可正確提示使用者改選 MP4 或 GIF |
| 5 | Threads 貼文含多個影片時存錯，抓到留言區影片 | 診斷 DOM 與網路攔截紀錄後發現，原本依「檔案大小最大」挑選影片，剛好留言區影片體積大於主貼文 | 改為保留網路載入順序（主貼文優先），並回傳 `ThreadsMediaItem` 清單，讓預覽區列出多個來源供使用者自行勾選 | 可正確優先對應主貼文，也支援多來源手動選擇 |
| 6 | 點擊「開啟資料夾」時檔案總管誤跳回「文件（Documents）」 | 原本使用 `subprocess.Popen(["explorer", f"/select,{target}"])`，當檔名含空白或全形括號／中日文時，整段 `/select,路徑` 被包在同一組引號內，導致 `explorer.exe` 解析失敗 | 在 [app/ui/app_window.py](app/ui/app_window.py) 改為 `subprocess.Popen(f'explorer /select,"{resolved}"')`，讓引號僅包裹檔案路徑並搭配 `normpath` / `resolve()` | 含中、日文與空白之檔名皆可準確定位並選取檔案 |
| 7 | Instagram 未登入回傳 `Empty media response` 時提示錯誤 | 錯誤翻譯比對順序使該訊息落入「讀取瀏覽器 Cookie 失敗」，造成使用者誤解 | 在 [app/helpers.py](app/helpers.py) 新增專屬映射，明確提醒需登入並建議透過登入中心或 `cookies.txt` 處理 | 實測能正確輸出中文說明與解法 |

### v2.0.0 自我 Code Review 四大檢視重點

1. **功能正確性（Bug 修正）**
   - **歷史紀錄格式標籤誤判**：[app/ui/widgets.py](app/ui/widgets.py) 原本僅判斷 `mp3` 與 `mp4`，導致 `gif`、`thumb`、`sub` 全被錯誤標示為 `MP4`。修正方式為抽離 `format_history_badge(fmt, quality)` 統一對應 5 種格式，並通過斷言測試。
   - **OpenCV 中文路徑讀寫失敗**：原生 `cv2.imread()` / `cv2.imwrite()` 在含有中文字元的 Windows 路徑會失敗。在 [app/vision.py](app/vision.py) 實作 `load_image_unicode()` 與 `save_image_unicode()`（`np.fromfile` + `cv2.imdecode` / `cv2.imencode`），確保中文與日文檔名皆可正常讀寫。
   - **人臉偵測與破壞性濾鏡順序**：若先執行 Canny 邊緣偵測或二值化再跑 Haar 人臉偵測會破壞特徵。調整 `apply_filter_pipeline()` 先在色彩調整後偵測人臉取得方框座標，再套用主濾鏡並疊加標註框。

2. **架構設計合理性**
   - 將純影像運算（`app/vision.py`）與 GUI 元件（`app/ui/vision_page.py`）**完全解耦**，不依賴 Tkinter/CustomTkinter，便於獨立測試與維護。
   - 於 `QueueTaskCard` 與 `HistoryRowCard` 加入 `on_analyze_vision` 回呼，串聯「下載 → 轉檔／裁切 → 影像分析」完整流程；並同步更新 `scripts/build.ps1` 的 `cv2` 打包設定。

3. **執行緒安全與效能優化**
   - 濾鏡滑桿與影片時間軸加入 debounce（`70ms` / `120ms`），並對下載進度更新進行節流（`0.15s`）減少 UI 重繪。
   - K-Means 主色調、Haar 人臉偵測、九宮格總覽、FFmpeg 轉檔／裁切與影音下載皆於背景執行緒執行，統一透過 `self.after(0, ...)` 更新畫面。

4. **錯誤處理與安全性完善**
   - 影片裁切加入完整防呆（不可為負、結束時間須大於開始時間、裁切模式至少填寫起或迄時間），所有 `cv2.VideoCapture` 皆以 `try ... finally: cap.release()` 釋放資源。
   - 透過 `.gitignore` 嚴格排除 `cookies.txt`、`auto_cookies.txt`、`threads_profile/`、`vendor/` 與測試媒體，避免憑證外洩或超過 GitHub 單檔 100 MB 限制。

---

## (d) 組員分工說明

本組為**單人組**，所有工作皆由個人獨立完成：

| 班級 | 學號 | 姓名 | 負責工作 |
| :--- | :--- | :--- | :--- |
| 資傳2 | 414040476 | 陳凱宥 | 系統架構設計、影音下載與轉檔模組開發、實戰除錯、影片片段裁切、OpenCV 影像處理與電腦視覺模組實作、GUI 整合、自我 Code Review、Git / GitHub 版本控管、`README.md` 與期末簡報／講稿製作 |

---

## 專案目錄結構

```text
git_local/
├── app/
│   ├── config.py             # 常數、版本號、路徑與 FFmpeg 偵測
│   ├── storage.py            # JSON 設定檔、歷史紀錄與待續佇列持久化
│   ├── helpers.py            # 錯誤中文化、時間戳解析、系統通知與防休眠
│   ├── media_info.py         # 網址解析、預覽資訊與縮圖載入
│   ├── threads_extractor.py  # Playwright 登入中心、執行緒鎖與 Threads 完整擷取
│   ├── converter.py          # FFmpeg 本機轉檔與影片片段裁切引擎
│   ├── downloader.py         # yt-dlp 多執行緒下載引擎與佇列管理
│   ├── vision.py             # OpenCV 影像處理、人臉偵測、清晰度、主色調與直方圖引擎
│   ├── ui/
│   │   ├── widgets.py        # 佇列與歷史紀錄卡片元件（含格式標籤修正）
│   │   ├── vision_page.py    # 影像處理與電腦視覺分析 GUI 分頁
│   │   └── app_window.py     # 主視窗、轉檔裁切頁與導覽整合
│   └── main.py               # 程式入口（單一實例防呆）
├── assets/                   # 應用程式圖示與來源圖片
├── scripts/                  # 圖示產生、PyInstaller 打包與 Inno Setup 腳本
├── MediaDownloader.spec      # PyInstaller 設定檔
├── requirements.txt          # Python 相依套件清單
├── .gitignore                # Git 忽略清單（排除打包檔、FFmpeg、影片與憑證）
└── README.md                 # 專題說明、除錯歷程與版本控管文件
```

## 提醒
請僅下載與處理您擁有合法授權或個人合理使用範圍之影音與影像內容，並遵守各平台服務條款及著作權規範。
