"""
API de la laiterie virtuelle.

Elle lit l'usine en OPC UA chaque seconde, applique le moteur de règles,
et expose le résultat en HTTP (JSON). Le chatbot interrogera cette API.

Lancer :  uvicorn api:app --reload
Docs   :  http://127.0.0.1:8000/docs
"""
import asyncio
import time
from contextlib import asynccontextmanager

import yaml
from asyncua import Client
from fastapi import FastAPI, HTTPException

import historien
from detecteur_ml import SurveillanceEquipements
from regles import evaluer, statut_equipement

URL_OPCUA = "opc.tcp://localhost:4840/laiterie/"
FICHIER_USINE = "usine.yaml"
DONNEES_TROP_VIEILLES = 5   # secondes

with open(FICHIER_USINE, encoding="utf-8") as f:
    CONFIG = yaml.safe_load(f)

# Modèle statistique : apprend au démarrage le fonctionnement normal de chaque équipement,
# dans chaque mode (production, CIP), à partir de journées simulées (quelques secondes)
detecteur = SurveillanceEquipements(CONFIG)

# Équipements liés : une panne de l'un change aussi les mesures de l'autre
LIES = {"P01": ["PAST01"], "PAST01": ["P01"], "P02": ["P01", "PAST01"], "V20": []}


def toutes_les_alarmes():
    """
    Alarmes des règles + alertes du modèle statistique.
    Une alerte du modèle est masquée si une règle signale déjà cet équipement ou un équipement lié
    (la règle suffit), ou si le modèle signale déjà l'équipement lié en amont (effet en cascade).
    """
    alarmes = evaluer(CONFIG, cache["mesures"], time.time() - cache["debut_phase_cip"])
    signales = {a["equipement"] for a in alarmes}
    for alarme_ml in detecteur.alarmes():
        equip = alarme_ml["equipement"]
        if equip in signales or any(lie in signales for lie in LIES.get(equip, [])):
            continue
        alarmes.append(alarme_ml)
        signales.add(equip)
    return alarmes

# Dernières données lues sur l'usine (mises à jour en arrière-plan)
cache = {
    "mesures": {},          # {(equipement, capteur): valeur}
    "pannes": "",
    "horodatage": 0.0,      # moment de la dernière lecture réussie
    "erreur": None,
    "phase_cip": None,
    "debut_phase_cip": 0.0,
    "historien": "pas encore démarré",
    "prochain_essai_historien": 0.0,
}


async def enregistrer_historique():
    """Envoie l'instantané courant à InfluxDB. Une panne d'InfluxDB ne bloque jamais l'API."""
    if time.time() < cache["prochain_essai_historien"]:
        return   # InfluxDB a échoué récemment : on attend avant de réessayer
    try:
        alarmes = toutes_les_alarmes()
        statuts = {nom: statut_equipement(nom, alarmes) for nom in CONFIG["equipements"]}
        await asyncio.to_thread(historien.ecrire, CONFIG, cache["mesures"], alarmes, statuts,
                                detecteur.etat["P01"])
        cache["historien"] = "ok"
    except Exception as e:
        cache["historien"] = f"InfluxDB indisponible ({type(e).__name__}). Lancer 'docker compose up -d'."
        cache["prochain_essai_historien"] = time.time() + 30


async def collecter():
    """Boucle d'arrière-plan : se connecte à l'usine et relit tous les capteurs chaque seconde."""
    while True:
        try:
            async with Client(URL_OPCUA) as client:
                idx = await client.get_namespace_index("http://laiterie/")
                racine = client.nodes.objects
                cles, noeuds = [], []
                for equip, infos in CONFIG["equipements"].items():
                    for capteur in infos["capteurs"]:
                        cles.append((equip, capteur))
                        noeuds.append(await racine.get_child([f"{idx}:{equip}", f"{idx}:{capteur}"]))
                noeud_pannes = await racine.get_child([f"{idx}:Simulation", f"{idx}:Pannes"])
                cache["erreur"] = None

                while True:
                    valeurs = await client.read_values(noeuds)
                    cache["mesures"] = dict(zip(cles, valeurs))
                    cache["pannes"] = await noeud_pannes.read_value() or ""
                    cache["horodatage"] = time.time()
                    detecteur.mettre_a_jour(cache["mesures"])

                    phase = cache["mesures"].get(("CIP01", "Phase"))
                    if phase != cache["phase_cip"]:
                        cache["phase_cip"] = phase
                        cache["debut_phase_cip"] = time.time()

                    await enregistrer_historique()

                    await asyncio.sleep(1)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            cache["erreur"] = f"Usine injoignable ({type(e).__name__}). Le serveur OPC UA est-il lancé ?"
            await asyncio.sleep(3)


@asynccontextmanager
async def lifespan(app):
    tache = asyncio.create_task(collecter())
    yield
    tache.cancel()


app = FastAPI(title="API Laiterie virtuelle", lifespan=lifespan)


def donnees_fraiches():
    """Refuse de répondre avec des données périmées : mieux vaut 'je ne sais pas' qu'une valeur fausse."""
    age = time.time() - cache["horodatage"]
    if cache["horodatage"] == 0 or age > DONNEES_TROP_VIEILLES:
        raise HTTPException(status_code=503, detail=cache["erreur"] or "Pas encore de données de l'usine.")
    return cache["mesures"], toutes_les_alarmes()


def decrire_equipement(nom, mesures, alarmes):
    infos = CONFIG["equipements"][nom]
    return {
        "equipement": nom,
        "description": infos["description"],
        "statut": statut_equipement(nom, alarmes),
        "mesures": {
            capteur: {"valeur": mesures.get((nom, capteur)), "unite": reglage.get("unite", "")}
            for capteur, reglage in infos["capteurs"].items()
        },
        "alarmes": [a for a in alarmes if a["equipement"] == nom],
    }


@app.get("/")
def accueil():
    return {"usine": CONFIG["usine"], "documentation": "/docs", "historien": cache["historien"]}


@app.get("/etat")
def etat_global():
    """Résumé de toute l'usine : statut de chaque équipement + alarmes actives."""
    mesures, alarmes = donnees_fraiches()
    statuts = {nom: statut_equipement(nom, alarmes) for nom in CONFIG["equipements"]}
    return {
        "usine": CONFIG["usine"],
        "horodatage": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(cache["horodatage"])),
        "nb_anomalies": sum(1 for a in alarmes if a["niveau"] == "ANOMALIE"),
        "nb_alertes": sum(1 for a in alarmes if a["niveau"] == "ALERTE"),
        "statuts": statuts,
        "alarmes": alarmes,
    }


@app.get("/equipements")
def liste_equipements():
    mesures, alarmes = donnees_fraiches()
    return [decrire_equipement(nom, mesures, alarmes) for nom in CONFIG["equipements"]]


@app.get("/equipements/{nom}")
def un_equipement(nom: str):
    nom = nom.upper()
    if nom not in CONFIG["equipements"]:
        raise HTTPException(status_code=404, detail=f"Équipement inconnu : {nom}. "
                            f"Équipements : {', '.join(CONFIG['equipements'])}")
    mesures, alarmes = donnees_fraiches()
    return decrire_equipement(nom, mesures, alarmes)


@app.get("/alarmes")
def liste_alarmes():
    _, alarmes = donnees_fraiches()
    return alarmes


@app.get("/ml")
def etat_modele_statistique():
    """Modèle statistique : pour chaque équipement, mode, score, seuil appris et variables responsables."""
    donnees_fraiches()
    return {"methode": "T² de Hotelling, une référence par équipement et par mode (production, CIP)",
            "equipements": detecteur.etat}


@app.get("/historique/{nom}/{capteur}")
def historique_capteur(nom: str, capteur: str, minutes: int = 15):
    """Évolution d'un capteur sur les dernières minutes : tendance, min/max, depuis quand hors plage."""
    nom = nom.upper()
    if nom not in CONFIG["equipements"]:
        raise HTTPException(status_code=404, detail=f"Équipement inconnu : {nom}.")
    capteurs = CONFIG["equipements"][nom]["capteurs"]
    # Tolère la casse : "temperature" -> "Temperature"
    capteur = next((c for c in capteurs if c.lower() == capteur.lower()), capteur)
    if capteur not in capteurs:
        raise HTTPException(status_code=404, detail=f"Capteur inconnu pour {nom}. "
                            f"Capteurs : {', '.join(capteurs)}")
    minutes = max(1, min(minutes, 24 * 60))
    try:
        resume = historien.historique(nom, capteur, capteurs[capteur], minutes)
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Historique indisponible ({type(e).__name__}). "
                            "InfluxDB est-il lancé ? (docker compose up -d)")
    return {"equipement": nom, "capteur": capteur, "minutes": minutes, **resume}
