@echo off
cd /d "%~dp0"
if exist "estudio-gpui\target\release\estudio-gpui.exe" (
    start "" "estudio-gpui\target\release\estudio-gpui.exe"
    exit /b
)
start "" /b powershell.exe -NoProfile -NonInteractive -WindowStyle Hidden -Command "Add-Type -AssemblyName System.Windows.Forms; try { $ErrorActionPreference='Stop'; cargo +nightly build --release -j 1 --manifest-path estudio-gpui\Cargo.toml; if ($LASTEXITCODE -ne 0) { throw 'Falha na compilacao.' }; Start-Process -FilePath '.\estudio-gpui\target\release\estudio-gpui.exe' } catch { [void][System.Windows.Forms.MessageBox]::Show('Nao foi possivel iniciar o aplicativo. Confira a instalacao do Rust nightly.','Conversa') }"
exit /b
