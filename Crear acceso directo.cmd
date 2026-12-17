@echo off
rem Crea en el escritorio un acceso directo "Pliego" que abre Pliego con doble clic.
cd /d "%~dp0"
powershell -NoProfile -Command "$here = (Get-Location).Path; $desk = [Environment]::GetFolderPath('Desktop'); $s = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $desk 'Pliego.lnk')); $s.TargetPath = (Join-Path $here 'Abrir Pliego.cmd'); $s.WorkingDirectory = $here; $s.IconLocation = (Join-Path $here 'assets\pliego.ico'); $s.WindowStyle = 7; $s.Description = 'Pliego, editor de PDF'; $s.Save()"
if errorlevel 1 (
  echo No se pudo crear el acceso directo.
  pause
  exit /b 1
)
echo Listo: en tu escritorio hay un acceso directo llamado Pliego.
pause
