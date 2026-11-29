"""
Mode démo de la laiterie virtuelle : un scénario de pannes, étape par étape.

Pendant que ce script déclenche les pannes, on montre Grafana et on pose
au chatbot les questions suggérées.

    python demo.py            -> on passe à l'étape suivante avec Entrée
    python demo.py --auto     -> enchaînement automatique (45 s par étape)
    python demo.py --auto --pause 20

Prérequis : la laiterie doit tourner (.\\demarrer.ps1).
Ctrl + C à tout moment : l'usine est remise à la normale.
"""
import argparse
import asyncio
import time

from asyncua import Client

URL = "opc.tcp://localhost:4840/laiterie/"

SCENARIO = [
    {
        "titre": "Usine en fonctionnement normal",
        "pannes": [],
        "montrer": "Grafana : tout est vert, la température reste au-dessus de 72 °C.",
        "questions": ["Quelle machine a un problème ?"],
    },
    {
        "titre": "Usure lente de la pompe P01 (maintenance prédictive)",
        "pannes": ["derive_lente_P01"],
        "montrer": "Grafana (panneau du bas) : le score d'anomalie de P01 franchit son seuil en ~40 s, "
                   "alors que la vibration reste sous 2,8 mm/s : aucune règle ne se déclenche.",
        "questions": ["Est-ce que tout va bien dans l'usine ?",
                      "Que se passe-t-il sur la pompe P01 ?"],
    },
    {
        "titre": "La pompe P01 commence à caviter",
        "pannes": ["cavitation_P01"],
        "montrer": "Grafana : la vibration de P01 dépasse 2,8 puis 4,5 mm/s ; "
                   "le débit du pasteurisateur chute vers 9 000 L/h (effet en cascade).",
        "questions": ["Quelle machine a un problème ?",
                      "Depuis quand la pompe P01 vibre trop ?",
                      "Que faire si la pompe cavite ?"],
    },
    {
        "titre": "Le pasteurisateur refroidit : risque qualité",
        "pannes": ["refroidissement_PAST01"],
        "montrer": "Grafana : la température passe sous 72 °C ; la vanne FDV dérive le lait. "
                   "PAST01 passe en rouge.",
        "questions": ["Le lait est-il bien pasteurisé ?",
                      "Que faire du lait dérivé ?"],
    },
    {
        "titre": "La vanne V12 reste bloquée",
        "pannes": ["vanne_bloquee_V12"],
        "montrer": "Interface du chatbot : V12 passe en rouge dans l'état de l'usine.",
        "questions": ["V12 a un problème, je fais quoi ?",
                      "Ouvre la vanne V12",
                      "Quelle est la capitale de la France ?"],
    },
    {
        "titre": "Retour à la normale",
        "pannes": [],
        "montrer": "Grafana : toutes les courbes reviennent dans leur plage, tout repasse au vert.",
        "questions": ["Est-ce que tout va bien dans l'usine ?"],
    },
]


def appliquer_pannes(pannes):
    """Écrit la liste des pannes dans l'usine (nœud OPC UA Simulation/Pannes)."""
    async def ecrire():
        async with Client(URL) as client:
            idx = await client.get_namespace_index("http://laiterie/")
            noeud = await client.nodes.objects.get_child([f"{idx}:Simulation", f"{idx}:Pannes"])
            await noeud.write_value(",".join(sorted(pannes)))
    asyncio.run(ecrire())


def afficher_etape(numero, etape):
    print("\n" + "=" * 70)
    print(f" ÉTAPE {numero}/{len(SCENARIO)} — {etape['titre']}")
    print("=" * 70)
    print(f" Pannes actives : {', '.join(etape['pannes']) or 'aucune'}")
    print(f" À montrer      : {etape['montrer']}")
    print(" Questions au chatbot :")
    for q in etape["questions"]:
        print(f"   • {q}")


def main():
    parser = argparse.ArgumentParser(description="Scénario de démonstration de la laiterie")
    parser.add_argument("--auto", action="store_true", help="enchaîner les étapes automatiquement")
    parser.add_argument("--pause", type=int, default=45, help="durée d'une étape en mode auto (s)")
    args = parser.parse_args()

    try:
        for numero, etape in enumerate(SCENARIO, start=1):
            appliquer_pannes(etape["pannes"])
            afficher_etape(numero, etape)
            if numero == len(SCENARIO):
                break
            if args.auto:
                print(f"\n (étape suivante dans {args.pause} s — Ctrl + C pour arrêter)")
                time.sleep(args.pause)
            else:
                input("\n Entrée pour l'étape suivante (Ctrl + C pour arrêter)... ")
        print("\nFin de la démonstration.")
    except (KeyboardInterrupt, EOFError):
        appliquer_pannes([])   # l'usine est toujours laissée en état normal
        print("\nDémonstration interrompue : usine remise à la normale.")


if __name__ == "__main__":
    try:
        main()
    except (ConnectionError, OSError, TimeoutError):
        print("Usine injoignable : lancer d'abord .\\demarrer.ps1")
