# Run once from your project folder: powershell -ExecutionPolicy Bypass -File .\setup.ps1
$ProjectDir = $PSScriptRoot
python -m pip install requests
g++ -static -mwindows "$ProjectDir\enforcer.cpp" -o "$ProjectDir\enforcer.exe"

$PythonW = Join-Path (Split-Path (Get-Command python).Source) "pythonw.exe"
if (-not (Test-Path $PythonW)) { $PythonW = (Get-Command python).Source }

$ShortcutPath = Join-Path ([Environment]::GetFolderPath("Desktop")) "Canvas Lockdown.lnk"
$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $PythonW
$Shortcut.Arguments = "`"$ProjectDir\canvas_lockdown.py`""
$Shortcut.WorkingDirectory = $ProjectDir
$Shortcut.Save()

$Bytes = [System.IO.File]::ReadAllBytes($ShortcutPath)
$Bytes[0x15] = $Bytes[0x15] -bor 0x20
[System.IO.File]::WriteAllBytes($ShortcutPath, $Bytes)

Write-Host "Setup complete! Desktop shortcut 'Canvas Lockdown' created."