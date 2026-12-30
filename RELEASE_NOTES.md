# v0.1.2｜2026-12-30 同版更新：本機臺灣繁體聽寫

版本和下載連結維持不變。先前已下載 v0.1.2 的使用者，請[重新下載 STT_ZH_0.1.2.zip](https://github.com/collinsuen/Local-Whisper-STT-Windows11-ZH/releases/download/v0.1.2/STT_ZH_0.1.2.zip)，確認解壓後有 taiwan_text.py，並依[繁中更新與安裝說明](https://github.com/collinsuen/Local-Whisper-STT-Windows11-ZH/blob/v0.1.2/README.md)操作。

- 「我要怎么使用」會轉為「我要怎麼使用」，「电脑软件和鼠标」會轉為「電腦軟體和滑鼠」。轉換在本機執行，涵蓋連續聽寫、暫緩輸入的文字及單段輸出。既有標點、英文、數字、網址及可辨識的指令盡量保留，純中文仍可自動加標點。
- 從原 v0.1.2 更新時，請先停止聽寫、備份檔案，在相同的 Python 3.10 環境執行 `py -3.10 -m pip install opencc==1.4.2`。在解壓目錄以 `py -3.10 -B taiwan_text.py` 驗證成功後，將 taiwan_text.py、punct_zh_light.py 和 gpu_test_client.py 複製到安裝目錄的 tmp。下次啟動聽寫即生效，不需重啟模型或更換熱鍵。
- Ctrl + Alt + Space 開始或停止。等待第一句不限時，停頓約 0.8 秒分段，連續講話約 24 秒切段。單次請求仍有 180 秒上限。失敗時保留錄音，不自動重送。Win + H 和剪貼簿不受影響。
- 全新安裝包含程式與測試。Python 3.10、AutoHotkey v1.1 Unicode、FFmpeg、Python 依賴和模型需另行安裝。新版安裝程式會先檢查 OpenCC，並拒絕覆寫現有安裝。
- 詞庫無法辨識每個人名、同音字或跨段語意。獨立服務的 WebSocket 回覆仍是模型原文。Windows 上以合成文字、模擬音訊及模型驗證，未測真實語音、麥克風及應用程式收字。
