"""Guardián: si el programa se cae (access violation, el controlador de la GPU, un DLL ajeno), lo vuelve a abrir solo.

Al arrancar, el programa deja un PowerShell oculto, fuera del grupo de la tarea programada, que espera a que su
proceso termine. Si terminó sin pasar por la salida normal (no está la marca de cierre limpio con su pid), no hay otra
copia abierta y no hay una actualización en curso, lo relanza con la tarea «Kizuna Image Forge» (como al iniciar
Windows). Freno: con tres relanzamientos en 15 minutos deja de intentar, para no entrar en un bucle.
"""
import base64
import os
import sys
from pathlib import Path

MARCA = "cierre-limpio.txt"
MARCA_PUENTE = "cierre-limpio-puente.txt"
TAREA = "Kizuna Image Forge"


def _ps(texto):
    return "'" + str(texto).replace("'", "''") + "'"


def script(pid, datos, traspaso, exe, solo_puente=False):
    log = Path(datos) / "guardian.log"
    que = "el puente" if solo_puente else "el programa"
    abrir = (f" Start-Process -FilePath {_ps(exe)} -ArgumentList '--solo-puente' -WindowStyle Hidden" if solo_puente else
             f" schtasks /Run /TN {_ps(TAREA)} | Out-Null;"
             f" if ($LASTEXITCODE -ne 0) {{ Start-Process -FilePath {_ps(exe)} -ArgumentList '--bandeja' }}")
    return (
        f"$p={int(pid)}; $log={_ps(log)}; $marca={_ps(Path(datos) / (MARCA_PUENTE if solo_puente else MARCA))}; $traspaso={_ps(traspaso)};"
        " function Anotar($t) { Add-Content -LiteralPath $log -Encoding UTF8"
        " -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + ' · ' + $t) };"
        " try { Wait-Process -Id $p -ErrorAction Stop } catch {};"
        " Start-Sleep -Seconds 15;"
        " if ((Test-Path -LiteralPath $marca) -and ((Get-Content -LiteralPath $marca -Raw).Trim() -eq \"$p\")) { exit };"
        " if (Get-Process -Name KizunaImageForge -ErrorAction SilentlyContinue) { exit };"
        " if ((Test-Path -LiteralPath $traspaso) -and"
        " ((Get-Item -LiteralPath $traspaso).LastWriteTime -gt (Get-Date).AddMinutes(-5))) {"
        " Anotar \"pid $p cerrado durante una actualización: no se relanza\"; exit };"
        " $desde = (Get-Date).AddMinutes(-15); $n = 0;"
        " foreach ($l in @(Get-Content -LiteralPath $log -ErrorAction SilentlyContinue)) {"
        f" if ($l -like '*relanza {que}*') {{ try {{"
        " if ([datetime]::ParseExact($l.Substring(0,19),'yyyy-MM-dd HH:mm:ss',$null) -gt $desde) { $n++ } } catch {} } };"
        " if ($n -ge 3) { Anotar \"pid $p se cayó otra vez: tres relanzamientos en 15 minutos, no se insiste\"; exit };"
        f" Anotar \"pid $p se cerró sin pasar por la salida: relanza {que}\";" + abrir
    )


def iniciar(datos, solo_puente=False):
    """Deja el guardián esperando a este proceso. Solo en el programa instalado (no al correr desde el código)."""
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return False
    from windows import actualizador
    try:
        marca = Path(datos) / (MARCA_PUENTE if solo_puente else MARCA)
        if marca.is_file():
            marca.unlink()
    except OSError:
        pass
    codigo = base64.b64encode(script(os.getpid(), datos, actualizador.downloads_folder() / "traspaso.log",
                                     sys.executable, solo_puente).encode("utf-16-le")).decode()
    comando = ("powershell.exe -NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass "
               f"-EncodedCommand {codigo}")
    return actualizador._launch_outside_job(comando, Path(datos))


def cierre_limpio(datos, solo_puente=False):
    """La salida normal (cerrar, bandeja → salir, actualizar): el guardián no relanza."""
    try:
        (Path(datos) / (MARCA_PUENTE if solo_puente else MARCA)).write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        pass


def recortar_log(datos, limite=200_000):
    log = Path(datos) / "guardian.log"
    try:
        if log.is_file() and log.stat().st_size > limite:
            log.write_text("".join(log.read_text(encoding="utf-8").splitlines(True)[-200:]), encoding="utf-8")
    except OSError:
        pass
