# Local Whisper STT 中文連續聽寫 v0.1.2

[下載完整程式包 STT_ZH_0.1.2.zip](https://github.com/collinsuen/Local-Whisper-STT-Windows11-ZH/releases/download/v0.1.2/STT_ZH_0.1.2.zip) · [發行說明](https://github.com/collinsuen/Local-Whisper-STT-Windows11-ZH/releases/tag/v0.1.2)

Windows 11 上的本機中文聽寫工具。使用 Python 版 OpenAI Whisper medium，固定以中文辨識。辨識不需雲端 API 金鑰，安裝依賴和第一次下載模型需要網路。模型可從本機載入後即可離線使用。輸出未強制轉繁體，閩南語辨識品質未經驗證。

安裝並啟動服務與熱鍵後，先點選要輸入的欄位，按一下 **Ctrl + Alt + Space**，等左上角出現 **Listening** 再開始說話。開啟後不必按住按鍵，也不用趕在倒數結束前講第一句。停頓約 0.8 秒，程式就會送出上一段辨識，之後仍會等下一句。再按一次同樣的熱鍵就會停止收音，已錄到的尾句會繼續處理。

程式啟動時不會自行打開麥克風，也不會接管 Windows 的 Win + H。文字由 AutoHotkey 直接輸入，過程不讀寫剪貼簿。請在私人環境使用，避免在密碼欄、付款頁面或其他敏感欄位開啟聽寫。

## 全新安裝

完整程式包包含服務、連續聽寫用戶端、標點程式、AutoHotkey 腳本、安裝及啟動批次檔與測試。Python、AutoHotkey、FFmpeg、第三方套件、驅動和模型需另行安裝。若已有可用的 v0.1.1，請直接看下方的升級步驟。

### 1. 準備執行環境

- 安裝 [Python 3.10 64 位元](https://www.python.org/downloads/windows/) 和 Windows Python Launcher。選擇供所有使用者安裝，讓 PythonCore 的 3.10 登錄項目與 `py -3.10` 指向相同環境。AHK 讀取系統登錄中的 WindowedExecutablePath，找不到時會尋找 Program Files 下的 Python310 資料夾。使用其他路徑或虛擬環境時，請同步調整腳本的 pythonw.exe 與啟動批次檔的 Python 路徑。
- 安裝 [AutoHotkey v1.1 Unicode](https://www.autohotkey.com/download/1.1/)。這份腳本使用 v1 語法，若同時有 v2，請指定以 v1 開啟。
- 安裝 [FFmpeg](https://ffmpeg.org/download.html)，讓 `ffmpeg -version` 可在新開的終端機執行。也可於安裝程式後將 ffmpeg.exe 放到安裝根目錄下的 `ffmpeg` 子資料夾，啟動批次檔會將它加入該程序的 PATH。
- 在 Windows 的「隱私權與安全性 → 麥克風」允許桌面應用程式使用麥克風。預設錄音裝置須支援 16 kHz、單聲道、16 位元 PCM。
- 依 [PyTorch 安裝指引](https://pytorch.org/get-started/locally/) 選擇支援 Python 3.10 與硬體的 torch 版本。可使用 CPU，速度視硬體而定。若有相容的 NVIDIA 驅動與 CUDA 版 PyTorch，程式會自動選用 GPU。請將所選安裝指令的 pip 換成 `py -3.10 -m pip`，確保環境一致。

在 PowerShell 中安裝其他套件並檢查環境。

```powershell
py -3.10 -m pip install openai-whisper==20250625 sounddevice==0.5.5 websocket-client==1.9.0 websocket-server==0.6.4
py -3.10 -c "import torch, whisper, sounddevice, websocket, websocket_server; print(torch.__version__, torch.cuda.is_available())"
```

最後一個值為 False 時會使用 CPU。此專案的目錄名沿用 whispercpp，實際引擎是 openai-whisper，不使用 ggml 模型檔。

### 2. 安裝與啟動

1. 下載上方版本包並解壓縮。在解壓目錄開啟 PowerShell，檢查腳本後執行 `.\00_Install_and_Setup.bat`。腳本會將六個執行檔案複製到系統磁碟的 `whispercpp` 及其 `tmp` 子資料夾。若偵測到既有同名檔案會停止，避免覆蓋設定。請確認使用者有資料夾寫入權限。
2. 在安裝目錄執行 `start_whisper_server.bat`。首次啟動會下載 medium 模型，等主控台出現 READY 再聽寫。請保留服務視窗，關閉服務前先結束聽寫，再在服務視窗按 Ctrl + C。不要同時啟動舊版背景服務與新版服務。
3. 用 AutoHotkey v1.1 執行安裝目錄的 `whisper_main.ahk`。啟動熱鍵腳本不會自動開始收音。預設不變更開機啟動設定。如需自動載入熱鍵，請只放一個指向該腳本的捷徑到 `shell:startup`，模型服務仍需另外啟動。
4. 如果視窗一閃即逝，可在 PowerShell 中使用以下指令查看啟動訊息。服務無法啟動時，先檢查同一連接埠是否已有程序監聽。

```powershell
Set-Location "$env:SystemDrive\whispercpp"
Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue
# 只有尚未啟動服務時才執行下一行
.\start_whisper_server.bat
```

## 從 v0.1.1 升級

1. 等錄音和轉寫結束，備份目前的 `tmp\gpu_test_client.py`、實際執行的 `whisper_main.ahk`，以及任何已有的 `tmp\dictation.py` 到啟動資料夾外。請先比對自訂安裝路徑和熱鍵設定。不要直接用舊版安裝批次檔更新。
2. 將新包的 `gpu_test_client.py` 和 `dictation.py` 放到安裝目錄的 `tmp`。保留已安裝的 `punct_zh_light.py`，若缺少則從包內補上。確認上述 Python 依賴已具備。
3. 將新包的 `whisper_main.ahk` 放到目前執行的腳本位置。若開機自動載入，用 Win + R 開啟 `shell:startup`，確認是腳本本身或捷徑指向的檔案。只留一個執行個體，從系統匣對該腳本選 **Reload This Script**。不要同時執行安裝目錄中的另一份。
4. 既有 v0.1.1 模型服務可繼續使用，以上三檔更新不需重啟服務。如要一併採用新版服務的音訊路徑檢查和主控台狀態，請另行備份 `tmp\whisper_server.py` 及根目錄的 `start_whisper_server.bat`，在停止既有服務後成對更新兩檔。若使用背景排程，請先確認不會重複啟動。
5. 若需還原，先停止聽寫，等候收尾，再將備份放回原位置並重載原腳本。原先沒有 dictation.py 時，可移出新增檔。若也換過伺服器，須在停止服務後還原相應兩檔再啟動。請保留仍需處理的音訊和文字。

## 收音、輸入及狀態

| 畫面提示 | 行為 |
| --- | --- |
| Starting | 正在準備輸入裝置。 |
| Listening | 麥克風開啟。未開口前只在記憶體循環保留約 0.3 秒音訊。 |
| Input held | 原視窗或焦點控制項改變，暫緩輸入。收音仍可能繼續。仍在聽寫時回到原欄位才會繼續輸入。 |
| Mic paused | 等候辨識的片段達 6 筆，或暫存接近上限。此時麥克風會暫停，空間可用時自動恢復。請等 Listening 後再說。 |
| Stopping / finishing | 先關閉收音，再處理已收的音訊。等 Dictation off 後才能啟動下一次。 |
| Dictation off | 本次已結束。若有保留檔案，提示會顯示工作資料夾。 |

停頓由音量門檻判定。太輕的語音可能被略過，環境噪音也可能觸發辨識。長時間連續說話會在約 24 秒分段，不加重疊，切點可能落在詞中。每段依序處理，兩次相同語句會各自輸入一次。系統會核對視窗代號、程序及可取得的焦點控制項，無法辨識同一個瀏覽器控制項中的所有網頁欄位，也無法確認目標程式是否接受輸入。請先停止聽寫再換頁或切換敏感欄位。

## 隱私及故障排除

- 用戶端將每段音訊寫入 `tmp\dictation\run-*`，僅透過本機 `ws://127.0.0.1:8765` 傳送檔案路徑給伺服器。服務沒有用戶驗證，不要對外開放連接埠。音訊和文字暫存均未加密，請限制工作目錄的讀取權限。
- 正常流程會在產生文字後移除該段 WAV，送出文字後移除文字暫存。連續模式不固定寫入 out.txt。辨識失敗的 WAV、停用時焦點不符的 TXT 和異常中斷的暫存可能保留，並不會自動重送。請在收尾後檢查、另存需要的資料，再清理不用的檔案。程式以 64 個音訊和文字檔為預算，預留收尾空間，包含先前保留檔。若未處理檔過多，會暫停或拒絕新工作。
- 待聽沒有時間上限。連續模式每段用 4 秒連線逾時，送出與等待回覆合計上限 180 秒。若失敗，保存該段後繼續下一段。舊式單段用戶端另有 60 秒連線重試預算，同樣只會送出一次。逾時不會取消伺服器已在做的工作。舊式失敗音檔保存在 `tmp\pending-*.wav`。
- 若顯示 Saved failed audio，請檢查模型服務、FFmpeg、路徑權限與裝置負載。若無法開啟麥克風，請檢查預設輸入裝置、Windows 麥克風權限及保留檔數量。若目標程式權限高於熱鍵程式或禁止模擬輸入，送出的文字可能不會出現。
- 此版不需要舊的錄音、停止批次檔和 soundfile 套件。請勿同時啟用舊版熱鍵。某些舊版停止批次檔會終止其他 FFmpeg 作業。

## 驗證範圍

在解壓目錄執行 `py -3.10 -B -m unittest discover -v`。測試使用合成 PCM、模擬裝置、模擬模型與隨機本機連接埠，另需 websocket-server 0.6.4。整合測試會使用新版伺服器的實際訊息處理程式與標點程式。這些測試不開啟實際麥克風，不操作剪貼簿，也不驗證真實音質或特定應用程式接受輸入的情況。
