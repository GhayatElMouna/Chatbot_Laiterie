"""
Notifications Windows de la laiterie.

Interroge l'API toutes les 5 secondes. À chaque nouvelle alarme (ou aggravation d'une
alerte en anomalie) et à chaque retour à la normale, une notification Windows s'affiche.
Tout reste sur le poste : aucune donnée n'est envoyée à un service extérieur.

Lancer :  python notifications.py      (lancé automatiquement par demarrer.ps1)
"""
import time

import httpx

URL_API = "http://127.0.0.1:8000"
INTERVALLE = 5                                     # secondes entre deux lectures
NIVEAUX = {"OK": 0, "ALERTE": 1, "ANOMALIE": 2}


def notifier(titre, texte):
    """Affiche une notification Windows (et l'écrit dans la fenêtre, au cas où)."""
    print(f"[{time.strftime('%H:%M:%S')}] {titre} : {texte}", flush=True)
    try:
        from plyer import notification
        notification.notify(title=titre[:63], message=texte[:250], app_name="Laiterie", timeout=10)
    except Exception as e:                         # pas de bureau Windows, plyer absent...
        print(f"   (notification Windows indisponible : {type(e).__name__})", flush=True)


def resume(message):
    """Première phrase du message de l'alarme (une notification doit rester courte)."""
    return message.split(". ")[0].rstrip(".") + "."


def main():
    print(f"Notifications de la laiterie : lecture de l'API toutes les {INTERVALLE} s (Ctrl+C pour arrêter)")
    connus = {}                                    # équipement -> niveau déjà notifié
    while True:
        try:
            reponse = httpx.get(f"{URL_API}/etat", timeout=3)
            reponse.raise_for_status()
            etat = reponse.json()
        except (httpx.HTTPError, ValueError):
            time.sleep(INTERVALLE)                 # API pas encore prête ou usine arrêtée
            continue

        actuels = {}                               # équipement -> (niveau, alarme la plus grave)
        for alarme in etat["alarmes"]:
            equip, niveau = alarme["equipement"], alarme["niveau"]
            if equip not in actuels or NIVEAUX[niveau] > NIVEAUX[actuels[equip][0]]:
                actuels[equip] = (niveau, alarme)

        for equip, (niveau, alarme) in actuels.items():
            if NIVEAUX[niveau] > NIVEAUX[connus.get(equip, "OK")]:
                origine = " (modèle statistique)" if alarme.get("origine") == "modele_statistique" else ""
                notifier(f"Laiterie : {niveau} sur {equip}{origine}", resume(alarme["message"]))
        for equip in connus:
            if equip not in actuels:
                notifier(f"Laiterie : {equip} revenu à la normale", "Plus aucune alarme sur cet équipement.")

        connus = {equip: niveau for equip, (niveau, _) in actuels.items()}
        time.sleep(INTERVALLE)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Notifications arrêtées.")
