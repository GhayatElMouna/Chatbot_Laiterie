# Démarre toute la laiterie virtuelle en une commande :
#   InfluxDB + Grafana (Docker), usine OPC UA, API, interface web.
# Usage :  .\demarrer.ps1
# Arrêt :  .\arreter.ps1

$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$fichierProcessus = Join-Path $PSScriptRoot ".processus.txt"

function Etape($texte) { Write-Host "`n==> $texte" -ForegroundColor Cyan }
function Ok($texte)    { Write-Host "    OK  $texte" -ForegroundColor Green }
function Alerte($texte){ Write-Host "    !!  $texte" -ForegroundColor Yellow }

function Attendre-Port($port, $nom, $secondes = 60) {
    for ($i = 0; $i -lt $secondes; $i++) {
        $client = New-Object System.Net.Sockets.TcpClient
        try {
            $client.Connect("127.0.0.1", $port)
            $client.Close()
            Ok "$nom répond (port $port)"
            return $true
        } catch {
            Start-Sleep -Seconds 1
        } finally {
            $client.Dispose()
        }
    }
    Alerte "$nom ne répond pas sur le port $port après $secondes s"
    return $false
}

function Lancer-Fenetre($titre, $arguments) {
    # Ouvre une nouvelle fenêtre PowerShell qui reste ouverte (pour voir les messages)
    $commande = "`$Host.UI.RawUI.WindowTitle = '$titre'; Set-Location '$PSScriptRoot'; & '$python' $arguments"
    $p = Start-Process powershell -ArgumentList "-NoExit", "-Command", $commande -PassThru
    Add-Content $fichierProcessus $p.Id
    Ok "$titre lancé dans une nouvelle fenêtre"
}

# --- 0. Vérifications ---
Etape "Vérifications"
if (-not (Test-Path $python)) {
    Write-Host "Environnement virtuel absent. Lancer d'abord :" -ForegroundColor Red
    Write-Host "  python -m venv .venv ; .venv\Scripts\activate ; pip install -r requirements.txt"
    exit 1
}
Ok "environnement virtuel trouvé"

# La laiterie tourne-t-elle déjà ? (l'usine écoute sur le port 4840)
$client = New-Object System.Net.Sockets.TcpClient
try { $client.Connect("127.0.0.1", 4840); $dejaLancee = $true } catch { $dejaLancee = $false } finally { $client.Dispose() }
if ($dejaLancee) {
    Alerte "La laiterie tourne déjà. Pour redémarrer : .\arreter.ps1 puis .\demarrer.ps1"
    Start-Process "http://localhost:8501"
    exit 0
}
if (Test-Path $fichierProcessus) { Remove-Item $fichierProcessus }

# --- 1. Docker : InfluxDB + Grafana ---
Etape "InfluxDB et Grafana (Docker)"
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    $dockerDesktop = "C:\Program Files\Docker\Docker\Docker Desktop.exe"
    if (Test-Path $dockerDesktop) {
        Alerte "Docker n'est pas démarré : ouverture de Docker Desktop (jusqu'à 2 min)..."
        Start-Process $dockerDesktop
        for ($i = 0; $i -lt 120; $i++) {
            Start-Sleep -Seconds 1
            docker info *> $null
            if ($LASTEXITCODE -eq 0) { break }
        }
    }
}
docker info *> $null
if ($LASTEXITCODE -eq 0) {
    docker compose up -d
    Ok "conteneurs démarrés"
} else {
    Alerte "Docker indisponible : l'historique et Grafana ne seront pas actifs (le reste fonctionne)"
}

# --- 2. Ollama + index des procédures ---
Etape "Modèle de langage (Ollama)"
try {
    Invoke-RestMethod "http://127.0.0.1:11434/api/tags" -TimeoutSec 3 | Out-Null
    Ok "Ollama répond"
} catch {
    Alerte "Ollama ne répond pas : ouvrir l'application Ollama (le chatbot en a besoin)"
}
if (-not (Test-Path "index_procedures.json")) {
    Alerte "index des procédures absent : construction..."
    & $python rag.py
}

# --- 3. Usine, API, interface ---
Etape "Usine virtuelle (OPC UA)"
Lancer-Fenetre "USINE" "serveur_laiterie.py"
Attendre-Port 4840 "Usine" | Out-Null

Etape "API et moteur de règles"
Lancer-Fenetre "API" "-m uvicorn api:app"
Attendre-Port 8000 "API" | Out-Null

Etape "Interface web du chatbot"
Lancer-Fenetre "CHAT" "-m streamlit run app.py --server.headless true"
Attendre-Port 8501 "Interface web" | Out-Null

Etape "Notifications Windows"
Lancer-Fenetre "NOTIFICATIONS" "notifications.py"

# --- 4. Ouverture des pages ---
Start-Process "http://localhost:8501"
Start-Process "http://localhost:3000"

Write-Host "`nLaiterie virtuelle démarrée." -ForegroundColor Green
Write-Host "  Chatbot  : http://localhost:8501"
Write-Host "  Grafana  : http://localhost:3000"
Write-Host "  API      : http://127.0.0.1:8000/docs"
Write-Host "  Pannes   : .\.venv\Scripts\python.exe panne.py liste"
Write-Host "  Arrêt    : .\arreter.ps1"