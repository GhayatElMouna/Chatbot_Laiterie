import asyncio
import yaml
from asyncua import Server, ua

from simulateur import Usine, PANNES_CONNUES, MODES_LIGNE

FICHIER_USINE = "usine.yaml"


def charger_usine(chemin):
    """Lit le fichier YAML qui décrit l'usine."""
    with open(chemin, encoding="utf-8") as f:
        return yaml.safe_load(f)


def lire_pannes(texte):
    """Transforme 'cavitation_P01,vanne_bloquee_V12' en ensemble de pannes connues."""
    noms = {p.strip() for p in texte.split(",") if p.strip()}
    return {p for p in noms if p in PANNES_CONNUES}


async def main():
    config = charger_usine(FICHIER_USINE)
    usine = Usine(config)

    # 1) Créer le serveur = la "machine virtuelle"
    server = Server()
    await server.init()
    server.set_endpoint("opc.tcp://0.0.0.0:4840/laiterie/")
    server.set_server_name(config["usine"])
    idx = await server.register_namespace("http://laiterie/")

    # 2) Créer automatiquement chaque équipement et ses capteurs
    noeuds = {}   # (equipement, capteur) -> noeud OPC UA
    for nom_equip, equip in config["equipements"].items():
        objet = await server.nodes.objects.add_object(idx, nom_equip)
        for nom_capteur, reglage in equip["capteurs"].items():
            valeur = reglage["valeur"]
            if isinstance(valeur, (int, float)):
                # Toujours en nombre à virgule (float), sinon OPC UA refuse 12000.5 dans un entier
                valeur = float(valeur)
            noeud = await objet.add_variable(idx, nom_capteur, valeur)
            noeuds[(nom_equip, nom_capteur)] = noeud

    # Les consignes des vannes peuvent être modifiées par un client
    for vanne in ("V10", "V11", "V12"):
        await noeuds[(vanne, "Consigne")].set_writable()
    # Le mode de la ligne (production, cip, arret) est choisi par l'opérateur
    await noeuds[("LIGNE", "Mode")].set_writable()

    # 3) Un objet "Simulation" pour déclencher des pannes depuis l'extérieur
    simulation = await server.nodes.objects.add_object(idx, "Simulation")
    noeud_pannes = await simulation.add_variable(idx, "Pannes", "", ua.VariantType.String)
    await noeud_pannes.set_writable()

    print(f"{config['usine']} démarrée : {len(config['equipements'])} équipements")
    print("Adresse : opc.tcp://localhost:4840/laiterie/")

    pannes_avant, mode_avant = set(), "production"
    async with server:
        while True:
            # 4) Lire les pannes demandées et les consignes actuelles
            pannes = lire_pannes(await noeud_pannes.read_value() or "")
            if pannes != pannes_avant:
                print(f"Pannes actives : {', '.join(sorted(pannes)) or 'aucune'}")
                pannes_avant = pannes
            for vanne in ("V10", "V11", "V12"):
                usine.etat[(vanne, "Consigne")] = await noeuds[(vanne, "Consigne")].read_value()

            mode = await noeuds[("LIGNE", "Mode")].read_value()
            if mode not in MODES_LIGNE:
                mode = mode_avant
            if mode != mode_avant:
                print(f"Mode de la ligne : {mode}")
                mode_avant = mode

            # 5) Faire avancer la physique d'une seconde, puis publier les mesures
            usine.pas(pannes, mode)
            for cle, valeur in usine.mesures().items():
                if cle[1] != "Consigne" and cle != ("LIGNE", "Mode"):   # les consignes sont écrites par les clients, pas par le simulateur
                    await noeuds[cle].write_value(valeur)

            await asyncio.sleep(1)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Laiterie virtuelle arrêtée.")