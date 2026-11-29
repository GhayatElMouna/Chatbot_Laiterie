# Arrête la laiterie virtuelle : ferme les fenêtres USINE, API, CHAT
# et arrête InfluxDB + Grafana (les données d'historique sont conservées).
# Usage :  .\arreter.ps1
#          .\arreter.ps1 -GarderDocker    (laisse InfluxDB et Grafana tourner)

param([switch]$GarderDocker)

Set-Location $PSScriptRoot
$fichierProcessus = Join-Path $PSScriptRoot ".processus.txt"

# 1) Fenêtres lancées par demarrer.ps1
if (Test-Path $fichierProcessus) {
    foreach ($id in Get-Content $fichierProcessus) {
        if ($id.Trim()) {
            # /T ferme aussi le programme Python lancé dans la fenêtre
            taskkill /PID $id.Trim() /T /F *> $null
        }
    }
    Remove-Item $fichierProcessus
}

# 2) Sécurité : tout programme encore présent sur les ports de l'usine, de l'API et du chat
$restants = Get-NetTCPConnection -State Listen -LocalPort 4840, 8000, 8501 -ErrorAction SilentlyContinue
foreach ($c in $restants) {
    Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue
}
Write-Host "Usine, API et interface arrêtées." -ForegroundColor Green

# 3) InfluxDB + Grafana
if (-not $GarderDocker) {
    docker compose down
    Write-Host "InfluxDB et Grafana arrêtés (historique conservé)." -ForegroundColor Green
}