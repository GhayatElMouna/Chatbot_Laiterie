import asyncio
import yaml
from asyncua import Client

URL = "opc.tcp://localhost:4840/laiterie/"
FICHIER_USINE = "usine.yaml"


async def main():
    with open(FICHIER_USINE, encoding="utf-8") as f:
        config = yaml.safe_load(f)

    async with Client(URL) as client:
        idx = await client.get_namespace_index("http://laiterie/")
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


if __name__ == "__main__":
    asyncio.run(main())
