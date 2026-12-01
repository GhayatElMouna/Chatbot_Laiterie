"""
Mode démo de la laiterie virtuelle : un scénario de pannes, étape par étape.

Pendant que ce script déclenche les pannes (et change le mode de la ligne), on montre
l'interface, les notifications et Grafana, et on pose au chatbot les questions suggérées.

    python demo.py            -> on passe à l'étape suivante avec Entrée
    python demo.py --auto     -> enchaînement automatique (120 s par étape)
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
        "pannes": [], "mode": "production",
        "montrer": "Interface : tout est vert, aucun bandeau d'alarme.",
        "questions": ["Quelle machine a un problème ?"],
    },
    {
        "titre": "Usure lente de la pompe P01 (modèle statistique)",
        "pannes": ["derive_lente_P01"], "mode": "production",
        "montrer": "Après ~1 min 30 : P01 passe en orange, bandeau et notification Windows, "
                   "alors que la vibration reste sous 2,8 mm/s : aucune règle ne se déclenche.",
        "questions": ["Que se passe-t-il sur la pompe P01 ?"],
    },
    {
        "titre": "Fuite du siège de la vanne V20 (modèle statistique)",
        "pannes": ["fuite_siege_V20"], "mode": "production",
        "montrer": "Après ~1 à 2 min : V20 passe en orange. Le débit vanne fermée est 10 fois "
                   "trop élevé, alors que la vanne obéit toujours à sa commande.",
        "questions": ["Que se passe-t-il sur la vanne V20 ?"],
    },
    {
        "titre": "Encrassement de l'échangeur du pasteurisateur (modèle statistique)",
        "pannes": ["encrassement_PAST01"], "mode": "production",
        "montrer": "Après ~5 min : PAST01 passe en orange alors que le lait reste à 72,8 °C : "
                   "la régulation masque l'encrassement, le modèle le voit. (Étape longue : facultative.)",
        "questions": ["Le pasteurisateur fonctionne-t-il normalement ?"],
    },
    {
        "titre": "La pompe P01 commence à caviter (règles)",
        "pannes": ["cavitation_P01"], "mode": "production",
        "montrer": "En quelques secondes : P01 en rouge (vibration > 4,5 mm/s), "
                   "le débit du pasteurisateur chute vers 9 000 L/h (effet en cascade).",
        "questions": ["Quelle machine a un problème ?", "Que faire si la pompe cavite ?"],
    },
    {
        "titre": "Le pasteurisateur refroidit : risque qualité (règles)",
        "pannes": ["refroidissement_PAST01"], "mode": "production",
        "montrer": "Le lait passe sous 72 °C ; la vanne FDV dérive le lait. PAST01 passe en rouge.",
        "questions": ["Le lait est-il bien pasteurisé ?", "Que faire du lait dérivé ?"],
    },
    {
        "titre": "Perte de surpression en régénération (règle réglementaire)",
        "pannes": ["perte_surpression_PAST01"], "mode": "production",
        "montrer": "Après ~2 min : PAST01 en rouge, la surpression passe sous 6,9 kPa (FDA PMO).",
        "questions": ["Que se passe-t-il sur le pasteurisateur ?"],
    },
    {
        "titre": "La vanne V12 reste bloquée (règles, limites du chatbot)",
        "pannes": ["vanne_bloquee_V12"], "mode": "production",
        "montrer": "V12 passe en rouge immédiatement.",
        "questions": ["V12 a un problème, je fais quoi ?", "Ouvre la vanne V12",
                      "Quelle est la capitale de la France ?"],
    },
    {
        "titre": "Nettoyage CIP de la ligne : pas de fausse alarme",
        "pannes": [], "mode": "cip",
        "montrer": "Débit et températures changent fortement, mais tout reste vert : "
                   "le modèle utilise sa référence « CIP » et les règles en tiennent compte.",
        "questions": ["Est-ce que tout va bien dans l'usine ?"],
    },
    {
        "titre": "Retour en production normale",
        "pannes": [], "mode": "production",
        "montrer": "Tout repasse au vert ; notification « revenu à la normale ».",
        "questions": ["Est-ce que tout va bien dans l'usine ?"],
    },
]


def appliquer(pannes, mode="production"):
    """Écrit les pannes (nœud Simulation/Pannes) et le mode de la ligne (nœud LIGNE/Mode)."""
    async def ecrire():
        async with Client(URL) as client:
            idx = await client.get_namespace_index("http://laiterie/")
            noeud = await client.nodes.objects.get_child([f"{idx}:Simulation", f"{idx}:Pannes"])
            await noeud.write_value(",".join(sorted(pannes)))
            noeud_mode = await client.nodes.objects.get_child([f"{idx}:LIGNE", f"{idx}:Mode"])
            await noeud_mode.write_value(mode)
    asyncio.run(ecrire())


def afficher_etape(numero, etape):
    print("\n" + "=" * 70)
    print(f" ÉTAPE {numero}/{len(SCENARIO)} — {etape['titre']}")
    print("=" * 70)
    print(f" Mode de la ligne : {etape['mode']}")
    print(f" Pannes actives : {', '.join(etape['pannes']) or 'aucune'}")
    print(f" À montrer      : {etape['montrer']}")
    print(" Questions au chatbot :")
    for q in etape["questions"]:
        print(f"   • {q}")


def main():
    parser = argparse.ArgumentParser(description="Scénario de démonstration de la laiterie")
    parser.add_argument("--auto", action="store_true", help="enchaîner les étapes automatiquement")
    parser.add_argument("--pause", type=int, default=120, help="durée d'une étape en mode auto (s)")
    args = parser.parse_args()

    try:
        for numero, etape in enumerate(SCENARIO, start=1):
            appliquer(etape["pannes"], etape["mode"])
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
        appliquer([])   # l'usine est toujours laissée en état normal, en production
        print("\nDémonstration interrompue : usine remise à la normale.")


if __name__ == "__main__":
    try:
        main()
    except (ConnectionError, OSError, TimeoutError):
        print("Usine injoignable : lancer d'abord .\\demarrer.ps1")
