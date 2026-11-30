# Assistant de supervision temps réel pour usine laitière

Un chatbot qui répond en langage naturel aux opérateurs d'une laiterie, **à partir des données réelles des capteurs**.

Le système lit l'usine en **OPC UA** (le standard de l'industrie), diagnostique son état avec des **règles métier explicables**, puis formule la réponse avec un **modèle de langage exécuté en local**. Aucune donnée ne quitte le site.

---

## Architecture

```mermaid
flowchart LR
    U["Usine<br/>(capteurs, PLC)"] -->|OPC UA| A["API + moteur de règles<br/>OK / ALERTE / ANOMALIE"]
    A -->|JSON| C["Chatbot<br/>LLM local + appel d'outils"]
    D["Procédures (RAG)<br/>base vectorielle Qdrant"] -->|passages + source| C
    C --> W["Interface web"]
    A -->|état en direct| W
    A -->|chaque seconde| H["Historique<br/>InfluxDB"]
    H --> G["Tableaux de bord<br/>Grafana"]
    H -->|tendances| C
    M["Modèle statistique<br/>(maintenance prédictive)"] -->|alerte précoce| A
```

| Couche | Rôle |
|---|---|
| **Usine** | Pasteurisateur HTST, 3 pompes, 3 vannes, 2 cuves et une station CIP, exposés en OPC UA |
| **Moteur de règles** | Diagnostic déterministe, avec un message et une recommandation pour chaque alarme |
| **API** | État de l'usine et alarmes en JSON ; refuse de répondre avec des données périmées |
| **Chatbot** | Comprend la question, **appelle l'API comme un outil**, puis reformule la réponse |
| **Procédures (RAG)** | Fiches de dépannage, procédures CIP et pasteurisation, consignes HACCP, indexées dans la base vectorielle Qdrant, recherchées par similarité sémantique et citées avec leur source |
| **Modèle statistique** | Apprend le fonctionnement normal de la pompe P01 et signale une dérive avant que les seuils de sécurité soient atteints |
| **Historique** | Mesures enregistrées chaque seconde dans InfluxDB ; tendances et « depuis quand ? » pour le chatbot |
| **Tableaux de bord** | Grafana : courbes avec seuils, statut des équipements dans le temps, compteurs d'alarmes |
| **Interface web** | Chat et tableau d'état en direct |

Le modèle de langage ne fait que **comprendre et formuler**. Les faits viennent des capteurs et de leur historique, les diagnostics viennent des règles, et les actions à mener viennent des procédures de l'usine.

---

## Points clés

- **Fiabilité** : chaque réponse s'appuie sur une lecture de l'usine. L'interface indique les données consultées.
- **Réponses actionnables** : quand un équipement est en défaut, l'assistant joint automatiquement la procédure correspondante et cite son fichier source. Une source qui ne provient pas des documents est supprimée de la réponse.
- **Maintenance prédictive** : un modèle statistique (T² de Hotelling) détecte l'usure progressive d'une pompe alors que toutes les mesures restent sous leurs seuils réglementaires. Méthode validée au préalable sur des données réelles de pompes et de vannes (voir [Détection d'anomalies](#détection-danomalies-machine-learning)).
- **Mémoire de l'usine** : l'assistant répond aux questions sur le passé (« depuis quand la pompe vibre-t-elle trop ? », « le débit baisse-t-il ? ») à partir de l'historique enregistré.
- **Diagnostic explicable** : les alarmes viennent de seuils issus de références industrielles et réglementaires (voir [Sources de données](#sources-de-données)).
- **Sécurité** : l'assistant est en **lecture seule**. Il ne commande jamais un équipement ; toute action reste réservée à un opérateur habilité, comme l'exige la démarche HACCP.
- **Périmètre maîtrisé** : il refuse les questions sans rapport avec l'usine (consigne du modèle et contrôle dans le code).
- **Confidentialité** : le modèle est exécuté localement, sans appel à un service externe.
- **Robustesse** : si la base d'historique ou la base vectorielle est indisponible, la supervision et le chatbot continuent de fonctionner.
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
| Recherche documentaire (RAG) | **Qwen3-Embedding 0.6B** + **Qdrant** | Base vectorielle des procédures, recherche par similarité cosinus ; repli en mémoire (NumPy) si Qdrant est indisponible |
| Détection d'anomalies | **NumPy**, **scikit-learn**, **pandas**, **Matplotlib** | T² de Hotelling et Isolation Forest, évaluation sur le jeu SKAB, figures |
| Historique | **InfluxDB 2** | Base de séries temporelles : une mesure par capteur et par seconde, conservée 7 jours |
| Tableaux de bord | **Grafana** | Supervision visuelle : seuils, statuts, compteurs d'alarmes (tableau de bord provisionné automatiquement) |
| Conteneurs | **Docker Compose** | Lancement d'InfluxDB, de Grafana et de Qdrant en une commande |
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

## Détection d'anomalies (machine learning)

Les règles métier utilisent des seuils génériques, identiques pour toutes les machines (par exemple 2,8 mm/s pour la vibration). Le modèle statistique apprend au contraire le **comportement normal propre à chaque équipement**, et signale un écart avant que ces seuils soient atteints.

### Méthode

- **T² de Hotelling** (distance de Mahalanobis) : mesure, à chaque seconde, l'écart entre l'état courant et le fonctionnement normal appris, en tenant compte des corrélations entre capteurs (vibration, courant, débit).
- Le seuil d'alerte est fixé au 99,5ᵉ centile du score en fonctionnement normal, avec une marge. Le score est lissé par une médiane glissante pour ignorer les pics isolés.

### Validation sur données réelles : SKAB

Avant d'être utilisée dans l'usine, la méthode a été évaluée sur le jeu public **SKAB** (*Skoltech Anomaly Benchmark*) : un banc d'essai réel pompe et vannes, 8 capteurs, 34 expériences de défaillance (fermeture de vanne, cavitation, balourd, fuites), soit 37 401 mesures.

| Méthode | F1 | MCC | Précision | Rappel |
|---|---|---|---|---|
| **T² de Hotelling** | **0,763** | **0,431** | 0,687 | 0,859 |
| Isolation Forest | 0,710 | 0,364 | 0,700 | 0,720 |
| Référence « toujours anomalie » | 0,698 | 0 | 0,537 | 1 |

- **34 défaillances détectées sur 34**, avec un délai médian de 5 à 39 s selon le type de défaut.
- Les anomalies représentent plus de la moitié des données SKAB. Le **MCC** est donc retenu comme indicateur principal : il vaut 0 pour un détecteur naïf, contre 0,43 pour la méthode retenue.
- **Limite** : le taux de fausses alarmes reste élevé sur SKAB (40 à 56 % des périodes étiquetées normales). Le score augmente souvent **avant** le début officiel de l'anomalie et ne redescend qu'après le retour complet du banc à son état initial.

![Exemple SKAB : fermeture de vanne détectée par le score T²](ml/resultats/skab_exemple_vanne.png)

### Application en direct : pompe P01

Le détecteur apprend le fonctionnement normal de P01 au démarrage de l'API, puis surveille la vibration et le courant de la pompe ainsi que le débit envoyé au pasteurisateur. Sur une **usure progressive simulée** :

| Indicateur | Résultat |
|---|---|
| Fausses alarmes sur 30 min de fonctionnement normal | 0 |
| Délai de détection de l'usure | ≈ 40 s (vibration à 1,65 mm/s) |
| Règles de seuil déclenchées pendant toute l'usure | aucune (vibration < 2,8 mm/s, courant < 14 A) |

L'alerte du modèle est transmise au chatbot et affichée dans Grafana (score et seuil appris). Lorsqu'une règle de sécurité est déjà déclenchée sur la pompe, l'alerte du modèle est masquée pour éviter les doublons.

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
git clone --depth 1 https://github.com/waico/SKAB.git data/SKAB   # optionnel : étude SKAB
```

**Lancement** (Windows, une seule commande) :

```powershell
.\demarrer.ps1      # démarre Docker (InfluxDB, Grafana, Qdrant), l'usine, l'API et l'interface
.\arreter.ps1       # arrête tout (l'historique est conservé)
```

**Démonstration** et **étude** :

```bash
python demo.py                    # scénario de pannes guidé, étape par étape
python panne.py liste             # déclencher une panne à la main
python ml/etude_skab.py           # reproduire l'étude sur données réelles
```

| Service | Adresse |
|---|---|
| Interface du chatbot | http://localhost:8501 |
| Tableau de bord Grafana | http://localhost:3000 (consultation libre ; administration : `admin` / `laiterie123`) |
| Documentation de l'API | http://127.0.0.1:8000/docs |
| Base vectorielle Qdrant | http://127.0.0.1:6433/dashboard |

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
| `detecteur_ml.py` · `ml/` | Détecteur statistique en direct, étude SKAB et résultats |
| `demarrer.ps1` · `arreter.ps1` · `demo.py` | Lancement, arrêt et scénario de démonstration |
| `historien.py` | Écriture et lecture de l'historique (InfluxDB) |
| `docker-compose.yml` · `grafana/` | InfluxDB, Grafana, Qdrant et tableau de bord provisionné |
| `chatbot.py` · `app.py` | Chatbot et interface web |
