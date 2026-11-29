# Assistant de supervision temps réel pour usine laitière

Un chatbot qui répond en langage naturel aux opérateurs d'une laiterie, **à partir des données réelles des capteurs**.

Le système lit l'usine en **OPC UA** (le standard de l'industrie), diagnostique son état avec des **règles métier explicables**, puis formule la réponse avec un **modèle de langage exécuté en local**. Aucune donnée ne quitte le site.

---

## Architecture

```mermaid
flowchart LR
    U["Usine<br/>(capteurs, PLC)"] -->|OPC UA| A["API + moteur de règles<br/>OK / ALERTE / ANOMALIE"]
    A -->|JSON| C["Chatbot<br/>LLM local + appel d'outils"]
    D["Procédures<br/>(RAG)"] -->|passages + source| C
    C --> W["Interface web"]
    A -->|état en direct| W
    A -->|chaque seconde| H["Historique<br/>InfluxDB"]
    H --> G["Tableaux de bord<br/>Grafana"]
    H -->|tendances| C
```

| Couche | Rôle |
|---|---|
| **Usine** | Pasteurisateur HTST, 3 pompes, 3 vannes, 2 cuves et une station CIP, exposés en OPC UA |
| **Moteur de règles** | Diagnostic déterministe, avec un message et une recommandation pour chaque alarme |
| **API** | État de l'usine et alarmes en JSON ; refuse de répondre avec des données périmées |
| **Chatbot** | Comprend la question, **appelle l'API comme un outil**, puis reformule la réponse |
| **Procédures (RAG)** | Fiches de dépannage, procédures CIP et pasteurisation, consignes HACCP, recherchées par similarité sémantique et citées avec leur source |
| **Historique** | Mesures enregistrées chaque seconde dans InfluxDB ; tendances et « depuis quand ? » pour le chatbot |
| **Tableaux de bord** | Grafana : courbes avec seuils, statut des équipements dans le temps, compteurs d'alarmes |
| **Interface web** | Chat et tableau d'état en direct |

Le modèle de langage ne fait que **comprendre et formuler**. Les faits viennent des capteurs et de leur historique, les diagnostics viennent des règles, et les actions à mener viennent des procédures de l'usine.

---

## Points clés

- **Fiabilité** : chaque réponse s'appuie sur une lecture de l'usine. L'interface indique les données consultées.
- **Réponses actionnables** : quand un équipement est en défaut, l'assistant joint automatiquement la procédure correspondante et cite son fichier source. Une source qui ne provient pas des documents est supprimée de la réponse.
- **Mémoire de l'usine** : l'assistant répond aux questions sur le passé (« depuis quand la pompe vibre-t-elle trop ? », « le débit baisse-t-il ? ») à partir de l'historique enregistré.
- **Diagnostic explicable** : les alarmes viennent de seuils issus de références industrielles et réglementaires (voir [Sources de données](#sources-de-données)).
- **Sécurité** : l'assistant est en **lecture seule**. Il ne commande jamais un équipement ; toute action reste réservée à un opérateur habilité, comme l'exige la démarche HACCP.
- **Périmètre maîtrisé** : il refuse les questions sans rapport avec l'usine (consigne du modèle et contrôle dans le code).
- **Confidentialité** : le modèle est exécuté localement, sans appel à un service externe.
- **Robustesse** : si la base d'historique est indisponible, la supervision et le chatbot continuent de fonctionner.
- **Prêt pour le terrain** : l'usine est aujourd'hui simulée. Pour se brancher sur de vrais automates, il suffit de remplacer le serveur simulé par l'adresse OPC UA de l'automate.

---

## Stack technique

| Domaine | Technologie | Utilisation dans le projet |
|---|---|---|
| Langage | **Python 3.10+** | Ensemble du projet |
| Communication industrielle | **OPC UA** — bibliothèque [asyncua](https://github.com/FreeOpcUa/opcua-asyncio) | Serveur de l'usine virtuelle et clients de lecture (API, déclenchement des pannes) |
| Configuration | **YAML** | Description de l'usine : équipements, capteurs, valeurs normales, plages de fonctionnement |
| API | **FastAPI** + Uvicorn | Exposition de l'état de l'usine et des alarmes en JSON, documentation interactive automatique |
| Modèle de langage | **Ollama** + **Qwen3 8B** | Modèle exécuté en local, avec appel d'outils (*tool calling*) pour interroger l'API |
| Recherche documentaire (RAG) | **Qwen3-Embedding 0.6B** + NumPy | Indexation des procédures et recherche par similarité cosinus |
| Historique | **InfluxDB 2** | Base de séries temporelles : une mesure par capteur et par seconde, conservée 7 jours |
| Tableaux de bord | **Grafana** | Supervision visuelle : seuils, statuts, compteurs d'alarmes (tableau de bord provisionné automatiquement) |
| Conteneurs | **Docker Compose** | Lancement d'InfluxDB et de Grafana en une commande |
| Interface | **Streamlit** | Interface web : chat et état de l'usine en direct |
| Versionnement | **Git** / GitHub | Historique du projet |

---

## Sources de données

### Données de l'usine

Les mesures sont **produites par une usine virtuelle**, car aucun jeu de données public ne couvre en temps réel une ligne laitière complète (pasteurisateur, cuves, nettoyage CIP). Le simulateur reproduit :

- un **bruit de mesure** sur chaque capteur, comme une vraie sonde ;
- une **dynamique réaliste** : les températures rejoignent leur consigne progressivement, les cuves réagissent lentement ;
- le **cycle CIP complet** : pré-rinçage, soude, rinçage, acide, désinfection ;
- des **pannes déclenchables à la demande**, avec des effets en cascade : vanne bloquée, cavitation de pompe, sous-pasteurisation, cuve trop chaude, CIP non conforme.

### Valeurs de référence

Les valeurs normales et les seuils d'alarme s'appuient sur des références publiques :

| Paramètre | Seuil utilisé | Référence |
|---|---|---|
| Pasteurisation HTST | 72 °C pendant 15 s minimum ; en dessous, le lait est dérivé | FDA — *Grade "A" Pasteurized Milk Ordinance* (PMO) |
| Stockage du lait cru | ≤ 6 °C | Règlement (CE) n° 853/2004, annexe III, section IX |
| Vibration des pompes | Alerte > 2,8 mm/s ; anomalie > 4,5 mm/s | ISO 10816-3 / ISO 20816-3 |
| Nettoyage en place (CIP) | Phases, températures (soude ≥ 70 °C) et concentrations | Tetra Pak — *Dairy Processing Handbook*, chapitre « Cleaning of dairy equipment » |

### Jeux de données publics de référence

Pour la validation de la détection d'anomalies sur des données réelles de pompes et de vannes :

- **SKAB** — *Skoltech Anomaly Benchmark* : banc pompe et vannes avec anomalies étiquetées — [github.com/waico/SKAB](https://github.com/waico/SKAB)
- **UCI — Condition Monitoring of Hydraulic Systems** : dégradation de vanne et fuites de pompe — [archive.ics.uci.edu/dataset/447](https://archive.ics.uci.edu/dataset/447)

---

## Installation rapide

**Prérequis** : Python 3.10+, Git, [Ollama](https://ollama.com/download) (une carte graphique est recommandée), [Docker Desktop](https://www.docker.com/products/docker-desktop/).

```bash
git clone <URL_DU_DEPOT>
cd <dossier_du_depot>
python -m venv .venv
.venv\Scripts\activate            # Linux / macOS : source .venv/bin/activate
pip install -r requirements.txt
ollama pull qwen3:8b
ollama pull qwen3-embedding:0.6b
python rag.py                     # construit l'index des procédures
docker compose up -d              # démarre InfluxDB et Grafana
```

**Lancement** (un terminal par commande, environnement virtuel activé) :

```bash
python serveur_laiterie.py        # 1. usine virtuelle (OPC UA)
uvicorn api:app                   # 2. API et moteur de règles
streamlit run app.py              # 3. interface web → http://localhost:8501
```

**Simuler une panne** (dans un 4e terminal) :

```bash
python panne.py activer vanne_bloquee_V12
python panne.py reset
```

| Service | Adresse |
|---|---|
| Interface du chatbot | http://localhost:8501 |
| Tableau de bord Grafana | http://localhost:3000 (consultation libre ; administration : `admin` / `laiterie123`) |
| Documentation de l'API | http://127.0.0.1:8000/docs |

> Les identifiants fournis dans `docker-compose.yml` sont destinés au développement uniquement.

---

## Structure

| Fichier | Contenu |
|---|---|
| `usine.yaml` | Description de l'usine : équipements, capteurs, plages normales |
| `simulateur.py` · `serveur_laiterie.py` | Usine virtuelle et serveur OPC UA |
| `panne.py` | Déclenchement des pannes |
| `regles.py` · `api.py` | Moteur de règles et API |
| `documents/` · `rag.py` | Procédures de l'usine et moteur de recherche (RAG) |
| `historien.py` | Écriture et lecture de l'historique (InfluxDB) |
| `docker-compose.yml` · `grafana/` | InfluxDB, Grafana et tableau de bord provisionné |
| `chatbot.py` · `app.py` | Chatbot et interface web |
