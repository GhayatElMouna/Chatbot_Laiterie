import asyncio
import random
import yaml
from asyncua import Server

FICHIER_USINE = "usine.yaml"


def charger_usine(chemin):
    """Lit le fichier YAML qui décrit l'usine."""
    with open(chemin, encoding="utf-8") as f:
        return yaml.safe_load(f)


async def main():
    config = charger_usine(FICHIER_USINE)

    # 1) Créer le serveur = la "machine virtuelle"
    server = Server()
    await server.init()
    server.set_endpoint("opc.tcp://0.0.0.0:4840/laiterie/")
    server.set_server_name(config["usine"])
    idx = await server.register_namespace("http://laiterie/")

    # 2) Créer automatiquement chaque équipement et ses capteurs
    #    capteurs_numeriques = liste de (noeud OPC UA, réglages du capteur)
    capteurs_numeriques = []
    for nom_equip, equip in config["equipements"].items():
        objet = await server.nodes.objects.add_object(idx, nom_equip)
        for nom_capteur, reglage in equip["capteurs"].items():
            valeur = reglage["valeur"]
            if isinstance(valeur, (int, float)):
                # Toujours en nombre à virgule (float), sinon OPC UA refuse 12000.5 dans un entier
                noeud = await objet.add_variable(idx, nom_capteur, float(valeur))
                capteurs_numeriques.append((noeud, reglage))
            else:
                noeud = await objet.add_variable(idx, nom_capteur, valeur)

    nb_equip = len(config["equipements"])
    print(f"{config['usine']} démarrée : {nb_equip} équipements, "
          f"{len(capteurs_numeriques)} capteurs numériques")
    print("Adresse : opc.tcp://localhost:4840/laiterie/")

    async with server:
        while True:
            # 3) Chaque seconde, chaque capteur numérique bouge autour de sa valeur normale
            for noeud, reglage in capteurs_numeriques:
                valeur = random.gauss(reglage["valeur"], reglage.get("bruit", 0))
                await noeud.write_value(round(float(valeur), 2))
            await asyncio.sleep(1)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Laiterie virtuelle arrêtée.")
