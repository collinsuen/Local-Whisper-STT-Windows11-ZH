#SingleInstance Force
#NoEnv
#MaxThreadsPerHotkey 1
SendMode Input
SetBatchLines, -1
CoordMode, ToolTip, Screen
EnvGet, disk, SystemDrive
base := disk . "\whispercpp\tmp"
RegRead, py, HKEY_LOCAL_MACHINE\SOFTWARE\Python\PythonCore\3.10\InstallPath, WindowedExecutablePath
if (!FileExist(py))
    py := A_ProgramFiles . "\Python310\pythonw.exe"
controller := DllCall("GetCurrentProcessId")
worker := 0
signal := 0
OnExit, Shutdown
return

^!Space::
    Critical
    if (worker) {
        if (!stopping) {
            DllCall("SetEvent", "Ptr", signal)
            stopping := true
            ToolTip, Stopping microphone... finishing queued text, 12, 12
        }
    } else {
        SetTimer, ClearStatus, Off
        target := WinExist("A")
        WinGet, app, PID, ahk_id %target%
        ControlGetFocus, field, ahk_id %target%
        if (!target || !app || !FileExist(py) || !FileExist(base . "\dictation.py")) {
            ToolTip, Dictation unavailable - check setup and the target window, 12, 12
            SetTimer, ClearStatus, -5000
            return
        }
        token := "run-" . controller . "-" . A_NowUTC . "-" . A_TickCount
        dir := base . "\dictation\" . token
        FileCreateDir, %dir%
        if (ErrorLevel) {
            ToolTip, Cannot create dictation folder, 12, 12
            SetTimer, ClearStatus, -5000
            return
        }
        signal := DllCall("CreateEventW", "Ptr", 0, "Int", 1, "Int", 0, "WStr", "Local\Whisper-" . token, "Ptr")
        if (!signal) {
            FileRemoveDir, %dir%
            ToolTip, Unable to open stop signal, 12, 12
            SetTimer, ClearStatus, -5000
            return
        }
        stopping := false
        held := false
        errors := 0
        seq := 1
        Run, "%py%" -B "%base%\dictation.py" %controller% "%dir%", %base%, Hide UseErrorLevel, worker
        if (ErrorLevel = "ERROR" || !worker) {
            DllCall("CloseHandle", "Ptr", signal)
            signal := worker := 0
            FileRemoveDir, %dir%
            ToolTip, Could not launch dictation, 12, 12
            SetTimer, ClearStatus, -5000
            return
        }
        ToolTip, Starting - Ctrl+Alt+Space to stop, 12, 12
        SetTimer, Poll, 100
    }
    Critical, Off
    KeyWait, Space
return

SameField(hwnd, pid, control) {
    if (!WinActive("ahk_id " . hwnd))
        return false
    WinGet, currentPid, PID, ahk_id %hwnd%
    ControlGetFocus, currentControl, ahk_id %hwnd%
    return (currentPid = pid && currentControl == control && WinActive("ahk_id " . hwnd))
}

Poll:
    Critical
    Process, Exist, %worker%
    alive := ErrorLevel
    same := SameField(target, app, field)
    if (stopping && !same)
        held := true
    item := dir . "\" . seq
    if (FileExist(item . ".err")) {
        FileDelete, %item%.err
        errors++
        seq++
        return
    }
    if (same && !held && FileExist(item . ".txt")) {
        FileRead, result, *P65001 %item%.txt
        if (ErrorLevel || result = "") {
            held := true
        } else if (SameField(target, app, field)) {
            FileMove, %item%.txt, %item%.sending
            if (!ErrorLevel) {
                if (SameField(target, app, field)) {
                    SendInput, {Text}%result%
                    FileDelete, %item%.sending
                    seq++
                } else {
                    FileMove, %item%.sending, %item%.txt
                }
                result := ""
                return
            }
            held := true
        } else {
            return
        }
    }
    if (alive) {
        status := FileExist(dir . "\listening") ? "Listening" : "Starting or finishing"
        if (FileExist(dir . "\paused"))
            status := "Mic paused - waiting for queue or storage"
        status .= stopping ? " - stopping" : " - Ctrl+Alt+Space to stop"
        if (!same || held)
            status .= " | Input held for original window"
        if (errors)
            status .= " | Saved failed audio: " . errors
        ToolTip, %status%, 12, 12
        return
    }
    SetTimer, Poll, Off
    DllCall("CloseHandle", "Ptr", signal)
    signal := worker := 0
    ok := FileExist(dir . "\done")
    FileDelete, %dir%\done
    FileDelete, %dir%\fault
    FileRemoveDir, %dir%
    remaining := FileExist(dir)
    status := ok ? "Dictation off" : "Dictation off - check microphone, setup or saved clips"
    if (remaining)
        status .= " | Check saved files in " . dir
    ToolTip, %status%, 12, 12
    SetTimer, ClearStatus, -8000
return

ClearStatus:
    ToolTip
return

Shutdown:
    if (signal) {
        DllCall("SetEvent", "Ptr", signal)
        DllCall("CloseHandle", "Ptr", signal)
    }
ExitApp
