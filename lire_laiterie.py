"""
Lecture de la laiterie virtuelle.

    python lire_laiterie.py            -> lit l'usine une fois
    python lire_laiterie.py --suivre   -> relit toutes les 2 secondes (Ctrl + C pour arrêter)
"""
import argparse
import asyncio
import yaml
from asyncua import Client

URL = "opc.tcp://localhost:4840/laiterie/"
FICHIER_USINE = "usine.yaml"


async def afficher_usine(client, idx, config):
    racine = client.nodes.objects
    print(f"=== {config['usine']} ===")
    for nom_equip, equip in config["equipements"].items():
        mesures = []
        for nom_capteur, reglage in equip["capteurs"].items():
            noeud = await racine.get_child([f"{idx}:{nom_equip}", f"{idx}:{nom_capteur}"])
            valeur = await noeud.read_value()
            unite = reglage.get("unite", "")
            mesures.append(f"{nom_capteur}={valeur} {unite}".strip())
        print(f"{nom_equip:6} ({equip['description']}) : " + " | ".join(mesures))

    pannes = await racine.get_child([f"{idx}:Simulation", f"{idx}:Pannes"])
    print(f"Pannes simulées actives : {await pannes.read_value() or 'aucune'}")


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--suivre", action="store_true", help="relire l'usine toutes les 2 secondes")
    args = parser.parse_args()

    with open(FICHIER_USINE, encoding="utf-8") as f:
        config = yaml.safe_load(f)

    async with Client(URL) as client:
        idx = await client.get_namespace_index("http://laiterie/")
        while True:
            await afficher_usine(client, idx, config)
            if not args.suivre:
                break
            print()
            await asyncio.sleep(2)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
