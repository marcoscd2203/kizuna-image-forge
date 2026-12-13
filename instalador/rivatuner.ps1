# Perfil de RivaTuner Statistics Server para Kizuna Image Forge: sin hooking. RTSS mete RTSSHooks64.dll en todo programa
# con gráficos para dibujar su overlay; dentro del programa (Qt + el puente con muchos hilos) estaba presente en el
# cierre por access violation del 12-12-2026 (volcado en %LOCALAPPDATA%\CrashDumps). El setup (como administrador)
# crea el perfil al instalar si RTSS está instalado; -Quitar borra los perfiles que creó. El overlay sigue en los juegos.
param([switch]$Quitar, [string]$Prueba)   # -Prueba: otra carpeta de RTSS, solo para probar el script

$programas = 'KizunaImageForge.exe', 'KizunaImageForgeMotor.exe'
$marca = '; Creado por el setup de Kizuna Image Forge'

$carpeta = $Prueba
if (-not $carpeta) {
    foreach ($clave in 'HKLM:\SOFTWARE\WOW6432Node\Unwinder\RTSS', 'HKLM:\SOFTWARE\Unwinder\RTSS') {
        $dir = (Get-ItemProperty -Path $clave -ErrorAction SilentlyContinue).InstallDir
        if ($dir -and (Test-Path -LiteralPath $dir)) { $carpeta = $dir; break }
    }
}
if (-not $carpeta) {
    $dir = Join-Path ${env:ProgramFiles(x86)} 'RivaTuner Statistics Server'
    if (Test-Path -LiteralPath $dir) { $carpeta = $dir }
}
if (-not $carpeta) { exit 0 }   # sin RivaTuner no hay nada que hacer

$perfiles = Join-Path $carpeta 'Profiles'
foreach ($programa in $programas) {
    $perfil = Join-Path $perfiles ($programa + '.cfg')
    if ($Quitar) {
        if ((Test-Path -LiteralPath $perfil) -and ((Get-Content -LiteralPath $perfil -Raw) -like "*$marca*")) {
            Remove-Item -LiteralPath $perfil -Force -ErrorAction SilentlyContinue
        }
        continue
    }
    New-Item -ItemType Directory -Path $perfiles -Force -ErrorAction SilentlyContinue | Out-Null
    if (Test-Path -LiteralPath $perfil) {
        # Un perfil que ya existía (hecho a mano): solo se apaga el hooking, el resto queda como estaba.
        $texto = Get-Content -LiteralPath $perfil -Raw
        if ($texto -match '(?m)^EnableHooking=0\s*$') { continue }
        if ($texto -match '(?m)^EnableHooking=\d+') {
            $texto = $texto -replace '(?m)^EnableHooking=\d+', 'EnableHooking=0'
        } elseif ($texto -match '(?m)^\[Hooking\]') {
            $texto = $texto -replace '(?m)^\[Hooking\]\s*$', "[Hooking]`r`nEnableHooking=0"
        } else {
            $texto = $texto.TrimEnd() + "`r`n[Hooking]`r`nEnableHooking=0`r`n"
        }
        Set-Content -LiteralPath $perfil -Value $texto -Encoding ASCII -NoNewline
    } else {
        Set-Content -LiteralPath $perfil -Value "$marca`r`n[Hooking]`r`nEnableHooking=0`r`n" -Encoding ASCII -NoNewline
    }
}
exit 0
