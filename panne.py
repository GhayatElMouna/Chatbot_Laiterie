"""
Télécommande des pannes de la laiterie virtuelle.

Exemples :
    python panne.py liste
    python panne.py activer cavitation_P01
    python panne.py desactiver cavitation_P01
    python panne.py reset
"""
import argparse
import asyncio
from asyncua import Client

from simulateur import PANNES_CONNUES

URL = "opc.tcp://localhost:4840/laiterie/"


async def main():
    parser = argparse.ArgumentParser(description="Déclencher ou arrêter des pannes simulées")
    parser.add_argument("action", choices=["liste", "activer", "desactiver", "reset"])
    parser.add_argument("panne", nargs="?", help="nom de la panne (pour activer / desactiver)")
    args = parser.parse_args()

    if args.action in ("activer", "desactiver") and args.panne not in PANNES_CONNUES:
        print(f"Panne inconnue : {args.panne}")
        print("Pannes possibles : " + ", ".join(PANNES_CONNUES))
        return

    async with Client(URL) as client:
        idx = await client.get_namespace_index("http://laiterie/")
        noeud = await client.nodes.objects.get_child([f"{idx}:Simulation", f"{idx}:Pannes"])
        actives = {p for p in (await noeud.read_value() or "").split(",") if p}

        if args.action == "activer":
            actives.add(args.panne)
        elif args.action == "desactiver":
            actives.discard(args.panne)
        elif args.action == "reset":
            actives = set()

        if args.action != "liste":
            await noeud.write_value(",".join(sorted(actives)))

        print("Pannes disponibles :")
        for nom, explication in PANNES_CONNUES.items():
            etat = "ACTIVE" if nom in actives else "  -   "
            print(f"  [{etat}] {nom:24} {explication}")


if __name__ == "__main__":
    asyncio.run(main())
