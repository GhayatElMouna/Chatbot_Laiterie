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
    M["Modèle statistique<br/>(un par équipement et par mode)"] -->|alerte précoce| A
    A -->|nouvelles alarmes| N["Notifications<br/>(interface + Windows)"]
```

| Couche | Rôle |
|---|---|
| **Usine** | Pasteurisateur HTST (échangeur à plaques régulé, régénération), 3 pompes, 4 vannes, 2 cuves et une station CIP, exposés en OPC UA ; la ligne passe en production, nettoyage CIP ou arrêt |
| **Moteur de règles** | Diagnostic déterministe adapté au mode de la ligne, avec un message et une recommandation pour chaque alarme |
| **API** | État de l'usine et alarmes en JSON ; refuse de répondre avec des données périmées |
| **Chatbot** | Comprend la question, **appelle l'API comme un outil**, puis reformule la réponse |
| **Procédures (RAG)** | Fiches de dépannage, procédures CIP et pasteurisation, consignes HACCP, indexées dans la base vectorielle Qdrant, recherchées par similarité sémantique et citées avec leur source |
| **Modèle statistique** | Apprend le fonctionnement normal de chaque équipement (pompes, échangeur du pasteurisateur, vanne), dans chaque mode, et signale usure, encrassement ou fuite avant que les seuils de sécurité soient atteints |
| **Historique** | Mesures enregistrées chaque seconde dans InfluxDB ; tendances et « depuis quand ? » pour le chatbot |
| **Tableaux de bord** | Grafana : courbes avec seuils, statut des équipements dans le temps, compteurs d'alarmes |
| **Interface web** | Chat, état de l'usine mis à jour toutes les 5 s, bandeau d'alarmes |
| **Notifications** | Notification dans l'interface et notification Windows à chaque nouvelle alarme et à chaque retour à la normale, sans service extérieur |

Le modèle de langage ne fait que **comprendre et formuler**. Les faits viennent des capteurs et de leur historique, les diagnostics viennent des règles, et les actions à mener viennent des procédures de l'usine.

---

## Points clés

- **Fiabilité** : chaque réponse s'appuie sur une lecture de l'usine. L'interface indique les données consultées.
- **Réponses actionnables** : quand un équipement est en défaut, l'assistant joint automatiquement la procédure correspondante et cite son fichier source. Une source qui ne provient pas des documents est supprimée de la réponse.
- **Maintenance prédictive multi-équipements** : un modèle statistique (T² de Hotelling) par équipement et par mode détecte l'usure d'une pompe, l'encrassement de l'échangeur du pasteurisateur ou la fuite d'une vanne alors que toutes les mesures restent sous leurs seuils réglementaires. Méthode validée au préalable sur des données réelles de pompes et de vannes (voir [Détection d'anomalies](#détection-danomalies-machine-learning)).
- **Modes de fonctionnement** : production, nettoyage CIP et arrêt ont chacun leur référence ; un nettoyage normal ne déclenche aucune fausse alarme.
- **Notifications** : chaque nouvelle alarme apparaît en bandeau dans l'interface et en notification Windows.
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
| Détection d'anomalies | **NumPy**, **scikit-learn**, **pandas**, **Matplotlib** | T² de Hotelling (covariance Ledoit-Wolf), modèle thermique de l'échangeur, Isolation Forest, évaluation sur SKAB, Tennessee Eastman et HAI |
| Historique | **InfluxDB 2** | Base de séries temporelles : une mesure par capteur et par seconde, conservée 7 jours |
| Tableaux de bord | **Grafana** | Supervision visuelle : seuils, statuts, compteurs d'alarmes (tableau de bord provisionné automatiquement) |
| Conteneurs | **Docker Compose** | Lancement d'InfluxDB, de Grafana et de Qdrant en une commande |
| Interface | **Streamlit** | Interface web : chat, état de l'usine en direct, bandeau d'alarmes |
| Notifications | **plyer** | Notifications Windows locales |
| Versionnement | **Git** / GitHub | Historique du projet |

---

## Sources de données

### Données de l'usine

Les mesures sont **produites par une usine virtuelle**, car aucun jeu de données public ne couvre en temps réel une ligne laitière complète (pasteurisateur, cuves, nettoyage CIP). Le simulateur reproduit :

- un **bruit de mesure** sur chaque capteur, comme une vraie sonde ;
- une **dynamique réaliste** : les températures rejoignent leur consigne progressivement, les cuves réagissent lentement ;
- le **cycle CIP complet** : pré-rinçage, soude, rinçage, acide, désinfection ;
- un **échangeur à plaques régulé** (méthode ε-NTU) : la régulation de l'eau chaude tient le lait à 72,8 °C ;
- trois **modes de la ligne** : production, nettoyage CIP, arrêt ;
- **11 pannes déclenchables à la demande**, avec des effets en cascade : vannes bloquées, vanne lente, fuite de siège, cavitation et usure de pompe, encrassement de l'échangeur, sous-pasteurisation, perte de surpression en régénération, cuve trop chaude, CIP non conforme.

### Valeurs de référence

Les valeurs normales et les seuils d'alarme s'appuient sur des références publiques :

| Paramètre | Seuil utilisé | Référence |
|---|---|---|
| Pasteurisation HTST | 72 °C pendant 15 s minimum ; en dessous, le lait est dérivé | FDA — *Grade "A" Pasteurized Milk Ordinance* (PMO) |
| Stockage du lait cru | ≤ 6 °C | Règlement (CE) n° 853/2004, annexe III, section IX |
| Vibration des pompes | Alerte > 2,8 mm/s ; anomalie > 4,5 mm/s | ISO 10816-3 / ISO 20816-3 |
| Régénération | Lait pasteurisé ≥ 6,9 kPa (1 psi) au-dessus du lait cru | FDA — *Pasteurized Milk Ordinance* (PMO) |
| Nettoyage en place (CIP) | Phases, températures (soude ≥ 70 °C) et concentrations | Tetra Pak — *Dairy Processing Handbook*, chapitre « Cleaning of dairy equipment » |

### Jeux de données publics de référence

Pour valider la détection d'anomalies sur des données industrielles réelles ou de référence :

- **SKAB** — *Skoltech Anomaly Benchmark* : banc réel pompe et vannes, anomalies étiquetées — [github.com/waico/SKAB](https://github.com/waico/SKAB)
- **Tennessee Eastman Process** (données de R. Braatz) : procédé de référence avec réacteur, condenseur (échangeur) et vannes de refroidissement, 21 pannes étiquetées — [github.com/camaramm/tennessee-eastman-profBraatz](https://github.com/camaramm/tennessee-eastman-profBraatz)
- **HAI 21.03** : variables d'automates d'un banc industriel réel, dont la commande et la position de 6 vannes — [github.com/icsdataset/hai](https://github.com/icsdataset/hai)

La méthode de l'échangeur (modèle thermique dont l'écart révèle l'encrassement) s'inspire de la thèse *Condition Monitoring of Heat Exchangers using Machine Learning* (NTNU / Equinor) — [github.com/hermanwh/master-thesis](https://github.com/hermanwh/master-thesis). Aucun jeu public ne contient de pannes étiquetées d'équipements laitiers : ces équipements sont validés sur l'usine virtuelle.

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

### Application en direct : plusieurs équipements

Au démarrage de l'API, le modèle apprend sur trois journées normales simulées (production, nettoyage CIP, arrêt) et fixe ses seuils sur une quatrième. Il tient **une référence par équipement et par mode** ; pendant 2 minutes après un démarrage ou un changement de mode, il ne rend pas de verdict.

| Équipement | Variables surveillées | Panne détectée avant les seuils | Délai |
|---|---|---|---|
| Pompes P01, P02 | Vibration, courant, débit | Usure progressive (vibration < 2,8 mm/s) | ≈ 1 min |
| Échangeur du pasteurisateur | Résidu d'un modèle thermique, pertes de charge / débit² | Encrassement masqué par la régulation (lait à 72,8 °C) | ≈ 4 à 5 min, à ≈ 2 % de perte d'échange |
| Vanne V20 | Temps d'ouverture et de fermeture, débits vanne ouverte et fermée | Fuite du siège, actionneur lent | ≈ 1 à 2 min |

- **0 fausse alarme** sur trois journées normales de test, nettoyage CIP compris.
- Les alertes du modèle sont transmises au chatbot (qui joint la procédure correspondante), à l'interface et aux notifications. Lorsqu'une règle de sécurité signale déjà l'équipement (ou un équipement lié), l'alerte du modèle est masquée pour éviter les doublons.

### Validation complémentaire

Le notebook `ml/maintenance_multi_equipements.ipynb` reprend l'ensemble de la démarche et l'applique à deux autres jeux publics :

- **Tennessee Eastman** : la vanne de refroidissement du réacteur qui colle et l'échelon de température de son eau sont détectés 100 % du temps par le détecteur du réacteur seul ; un détecteur par unité localise la panne. La vanne du condenseur qui colle, réputée parmi les pannes les plus difficiles du banc, reste non détectée.
- **HAI** : sur des données d'automates réelles, 20 anomalies sur 33 sont repérées (commande contre position des vannes + T²), avec 1,6 % de fausses alarmes. Ces anomalies sont des attaques injectées, pas de l'usure.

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
python panne.py mode cip          # changer le mode de la ligne (production, cip, arret)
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
| `detecteur_ml.py` · `ml/` | Modèle statistique multi-équipements en direct, étude SKAB, notebook de validation et résultats |
| `demarrer.ps1` · `arreter.ps1` · `demo.py` | Lancement, arrêt et scénario de démonstration |
| `historien.py` | Écriture et lecture de l'historique (InfluxDB) |
| `docker-compose.yml` · `grafana/` | InfluxDB, Grafana, Qdrant et tableau de bord provisionné |
| `chatbot.py` · `app.py` | Chatbot et interface web |
| `notifications.py` | Notifications Windows des alarmes |
