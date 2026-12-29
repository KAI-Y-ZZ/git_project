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
| `v1.0.0` | 建立基礎架構：設定檔、JSON 儲存、yt-dlp 下載佇列與 CustomTkinter 主視窗 |
| `v1.5.0` | 加入本機 FFmpeg 轉檔（MP3/GIF/壓縮 MP4）、Playwright 帳號登入中心與 Threads 擷取、剪貼簿偵測與錯誤中文化 |
| `v2.0.0` | 新增 OpenCV **影像處理與電腦視覺分析模組**（`app/vision.py`、`app/ui/vision_page.py`），整合 7 種濾鏡、Haar 人臉偵測、Laplacian 清晰度、K-Means 主色調、RGB 直方圖、並排對比與九宮格總覽；修正歷史紀錄格式標籤誤判並補齊 `.gitignore` 與完整文件 |

---

## (c) 自我 Code Review 與版本優化過程

由於本組為單人組，我在整合 v2.0.0 與準備 Git 提交前，依照以下四項 Code Review 重點逐一檢視與重構程式碼：

1. **功能正確性（Bug 修正）**
   - **問題 1：`HistoryRowCard` 格式標籤誤判**  
     原本 [app/ui/widgets.py](app/ui/widgets.py) 僅判斷 `mp3` 與 `mp4`，導致 `gif`、`thumb`（僅封面縮圖）、`sub`（僅字幕）在歷史紀錄頁全部被錯誤顯示為 `MP4`。  
     **優化方式**：抽離獨立函式 `format_history_badge(fmt, quality)` 統一對應 5 種格式，並加上斷言測試驗證。
   - **問題 2：Windows 中文路徑導致 OpenCV 讀寫失敗**  
     OpenCV 原生的 `cv2.imread()` / `cv2.imwrite()` 在含有中文字元（如 `E:\期末報告\...`）的路徑下會靜默失敗。  
     **優化方式**：在 [app/vision.py](app/vision.py) 實作 `load_image_unicode()` 與 `save_image_unicode()`，改用 `np.fromfile` + `cv2.imdecode` 與 `cv2.imencode` + `.tofile()`，確保中文與日文檔名皆可正常讀寫。
   - **問題 3：人臉偵測與破壞性濾鏡的執行順序**  
     若先套用 Canny 邊緣偵測或二值化再跑 Haar 人臉偵測，偵測率會大幅下降。  
     **優化方式**：調整 `apply_filter_pipeline()` 管線順序，先完成亮度／對比／飽和度調整後執行人臉偵測取得座標，再套用主濾鏡，最後將人臉方框疊加於輸出圖上。

2. **架構設計合理性**
   - 將電腦視覺演算法（`app/vision.py`）與介面元件（`app/ui/vision_page.py`）**完全解耦**，讓影像處理函式不依賴 Tkinter/CustomTkinter，便於自動化測試與未來重複利用。
   - 在 `QueueTaskCard` 與 `HistoryRowCard` 新增可選回呼 `on_analyze_vision`，讓剛下載完的影片能直接一鍵送進影像分析頁，形成完整工作流。
   - 清理冗餘與未使用程式碼（例如移除 `render_rgb_histogram` 中未使用變數），並更新 `scripts/build.ps1` 加入 `cv2`、`app.vision`、`app.ui.vision_page` 的打包參數。

3. **執行緒安全與效能優化**
   - 拖動濾鏡滑桿與影片時間軸時加入 debounce（`70ms` / `120ms`）避免介面卡頓。
   - 耗時操作（K-Means 主色調、Haar 人臉分析、九宮格影格總覽、FFmpeg 轉檔、影音下載）全數移至背景執行緒，並透過 `self.after(0, ...)` 回到主執行緒安全更新 UI。

4. **錯誤處理與安全性完善**
   - 所有檔案開啟、影片解碼、編碼儲存皆有明確的中文例外訊息與 `messagebox` 提示；`probe_video` 與 `extract_video_frame` 使用 `try ... finally: cap.release()` 確保資源正確釋放。
   - 透過 `.gitignore` 嚴格排除 `cookies.txt`、`auto_cookies.txt`、`threads_profile/` 等憑證與本機紀錄檔，避免誤推送至 Public Repository。

---

## (d) 組員分工說明

本組為**單人組**，所有工作皆由個人獨立完成：

| 班級 | 學號 | 姓名 | 負責工作 |
| :--- | :--- | :--- | :--- |
| 資傳2 | 414040476 | 陳凱宥 | 系統架構設計、影音下載與轉檔模組開發、OpenCV 影像處理與電腦視覺模組實作、GUI 整合、自我 Code Review 與缺陷修正、Git / GitHub 版本控管、`README.md` 與期末簡報製作 |

---

## 專案目錄結構

```text
git_local/
├── app/
│   ├── config.py             # 常數、版本號、路徑與 FFmpeg 偵測
│   ├── storage.py            # JSON 設定檔、歷史紀錄與佇列持久化
│   ├── helpers.py            # 錯誤中文化、時間戳解析、系統通知與捷徑
│   ├── media_info.py         # 網址解析、預覽資訊與縮圖載入
│   ├── threads_extractor.py  # Playwright 登入中心與 Threads 擷取
│   ├── converter.py          # FFmpeg 本機轉檔引擎（MP3 / GIF / MP4 壓縮）
│   ├── downloader.py         # yt-dlp 多執行緒下載引擎與佇列管理
│   ├── vision.py             # OpenCV 影像處理、人臉偵測、清晰度、主色調與直方圖引擎
│   ├── ui/
│   │   ├── widgets.py        # 佇列與歷史紀錄卡片元件（含格式標籤修正）
│   │   ├── vision_page.py    # 影像處理與電腦視覺分析 GUI 分頁
│   │   └── app_window.py     # 主視窗與左側導覽列整合
│   └── main.py               # 程式入口（單一實例防呆）
├── assets/                   # 應用程式圖示與來源圖片
├── scripts/                  # 圖示產生、PyInstaller 打包與 Inno Setup 腳本
├── MediaDownloader.spec      # PyInstaller 設定檔
├── requirements.txt          # Python 相依套件清單
├── .gitignore                # Git 忽略清單（排除打包檔、影片與憑證）
└── README.md                 # 專題說明與版本控管文件
```

## 提醒
請僅下載與處理您擁有合法授權或個人合理使用範圍之影音與影像內容，並遵守各平台服務條款及著作權規範。
