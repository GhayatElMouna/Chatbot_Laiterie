"""
Historien de la laiterie : enregistre les mesures dans InfluxDB et les relit.

- ecrire(...)      : appelé par l'API chaque seconde (mesures, statuts, nombre d'alarmes)
- historique(...)  : résumé de l'évolution d'un capteur sur les N dernières minutes,
                     utilisé par le chatbot pour répondre à "depuis quand ?" / "ça monte ?"

InfluxDB tourne dans Docker (docker compose up -d). Si InfluxDB est arrêté,
l'API continue de fonctionner normalement : seul l'historique est indisponible.
"""
import os
from datetime import datetime, timezone

from influxdb_client import InfluxDBClient, Point
from influxdb_client.client.write_api import SYNCHRONOUS

INFLUX_URL = os.getenv("INFLUX_URL", "http://127.0.0.1:8086")
INFLUX_TOKEN = os.getenv("INFLUX_TOKEN", "laiterie-token-dev")
INFLUX_ORG = os.getenv("INFLUX_ORG", "laiterie")
INFLUX_BUCKET = os.getenv("INFLUX_BUCKET", "mesures")

NIVEAUX = {"OK": 0, "ALERTE": 1, "ANOMALIE": 2}
NB_POINTS_RESUME = 8     # nombre de points d'échantillon renvoyés au chatbot

_client = None


def _connexion():
    global _client
    if _client is None:
        _client = InfluxDBClient(url=INFLUX_URL, token=INFLUX_TOKEN, org=INFLUX_ORG, timeout=3000)
    return _client


# ---------------------------------------------------------------------------
# Écriture
# ---------------------------------------------------------------------------
def ecrire(config, mesures, alarmes, statuts, ml=None):
    """Enregistre un instantané de l'usine (appelé chaque seconde par l'API)."""
    maintenant = datetime.now(timezone.utc)
    points = []

    for equip, infos in config["equipements"].items():
        p = Point("capteurs").tag("equipement", equip).time(maintenant)
        for capteur in infos["capteurs"]:
            valeur = mesures.get((equip, capteur))
            if isinstance(valeur, (int, float)):
                p = p.field(capteur, float(valeur))
            elif valeur is not None:
                p = p.field(capteur, str(valeur))
        points.append(p)
        points.append(Point("statuts").tag("equipement", equip)
                      .field("niveau", NIVEAUX[statuts[equip]]).time(maintenant))

    points.append(Point("resume")
                  .field("nb_anomalies", sum(1 for a in alarmes if a["niveau"] == "ANOMALIE"))
                  .field("nb_alertes", sum(1 for a in alarmes if a["niveau"] == "ALERTE"))
                  .time(maintenant))

    if ml and ml.get("score") is not None:
        points.append(Point("ml").tag("equipement", "P01")
                      .field("score", float(ml["score"])).field("seuil", float(ml["seuil"]))
                      .time(maintenant))

    _connexion().write_api(write_options=SYNCHRONOUS).write(bucket=INFLUX_BUCKET, record=points)


# ---------------------------------------------------------------------------
# Lecture
# ---------------------------------------------------------------------------
def _heure(t):
    return t.astimezone().strftime("%H:%M:%S")


def _duree(secondes):
    secondes = int(secondes)
    return f"{secondes // 60} min {secondes % 60} s" if secondes >= 60 else f"{secondes} s"


def analyser(points, reglage):
    """
    points  : liste de (datetime, valeur) triée dans le temps
    reglage : réglages du capteur dans usine.yaml (unite, min, max)
    Renvoie un résumé lisible : tendance, min/max, et depuis quand la valeur est anormale.
    """
    if not points:
        return {"resultat": "Aucune donnée enregistrée sur cette période."}

    maintenant = points[-1][0]
    pas = max(1, len(points) // NB_POINTS_RESUME)
    echantillon = [{"heure": _heure(t), "valeur": v} for t, v in points[::pas]]
    if echantillon[-1]["heure"] != _heure(points[-1][0]):
        echantillon.append({"heure": _heure(points[-1][0]), "valeur": points[-1][1]})

    # Capteur texte (position de vanne, phase du CIP...) : on liste les changements
    if not isinstance(points[-1][1], (int, float)):
        changements, precedente = [], None
        for t, v in points:
            if v != precedente:
                changements.append({"heure": _heure(t), "valeur": v})
                precedente = v
        debut_actuelle = points[0][0]
        for i in range(len(points) - 1, 0, -1):
            if points[i - 1][1] != points[-1][1]:
                debut_actuelle = points[i][0]
                break
        return {
            "valeur_actuelle": points[-1][1],
            "valeur_actuelle_depuis": f"{_heure(debut_actuelle)} "
                                      f"({_duree((maintenant - debut_actuelle).total_seconds())})",
            "changements": changements[-10:],
        }

    # Capteur numérique
    valeurs = [v for _, v in points]
    unite = reglage.get("unite", "")
    premier, dernier = valeurs[0], valeurs[-1]
    ecart = dernier - premier
    seuil_tendance = max(abs(premier) * 0.02, 0.05)   # moins de 2 % de variation : stable
    tendance = "stable" if abs(ecart) < seuil_tendance else ("en hausse" if ecart > 0 else "en baisse")

    resume = {
        "unite": unite,
        "periode": f"{_heure(points[0][0])} → {_heure(maintenant)}",
        "valeur_actuelle": round(dernier, 2),
        "minimum": round(min(valeurs), 2),
        "maximum": round(max(valeurs), 2),
        "moyenne": round(sum(valeurs) / len(valeurs), 2),
        "tendance": f"{tendance} ({ecart:+.2f} {unite} sur la période)",
        "echantillon": echantillon,
    }

    if "min" in reglage and "max" in reglage:
        resume["plage_normale"] = f"{reglage['min']} – {reglage['max']} {unite}"
        hors_plage = not (reglage["min"] <= dernier <= reglage["max"])
        if hors_plage:
            debut = points[-1][0]
            for t, v in reversed(points):
                if reglage["min"] <= v <= reglage["max"]:
                    break
                debut = t
            resume["hors_plage_depuis"] = (f"{_heure(debut)} "
                                           f"({_duree((maintenant - debut).total_seconds())})")
        else:
            resume["hors_plage_depuis"] = "valeur actuellement dans la plage normale"
    return resume


def historique(equipement, capteur, reglage, minutes=15):
    """Lit l'historique d'un capteur dans InfluxDB et le résume."""
    requete = f'''
from(bucket: "{INFLUX_BUCKET}")
  |> range(start: -{int(minutes)}m)
  |> filter(fn: (r) => r._measurement == "capteurs"
                       and r.equipement == "{equipement}"
                       and r._field == "{capteur}")
  |> sort(columns: ["_time"])
'''
    tables = _connexion().query_api().query(requete, org=INFLUX_ORG)
    points = [(enr.get_time(), enr.get_value()) for table in tables for enr in table.records]
    points.sort(key=lambda p: p[0])
    return analyser(points, reglage)
