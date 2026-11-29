"""
Chatbot de la laiterie virtuelle (Ollama + Qwen3, 100 % local).

Le modèle ne connaît PAS l'état de l'usine. Pour répondre, il appelle des
"outils" (des fonctions Python) qui interrogent l'API FastAPI. Il reformule
ensuite les vraies valeurs en français.

Prérequis (3 terminaux) :
    1) python serveur_laiterie.py
    2) uvicorn api:app
    3) python chatbot.py
"""
import json

import httpx
import ollama
import yaml

MODELE = "qwen3:8b"
URL_API = "http://127.0.0.1:8000"
MAX_APPELS_OUTILS = 5

MESSAGE_HORS_SUJET = (
    "Je ne connais pas la réponse : je suis l'assistant de supervision de l'usine et je "
    "réponds uniquement aux questions sur l'état des équipements (pasteurisateur, pompes, "
    "vannes, cuves, CIP) et sur les problèmes en cours."
)

with open("usine.yaml", encoding="utf-8") as f:
    CONFIG = yaml.safe_load(f)


# ---------------------------------------------------------------------------
# 1) Les OUTILS : ce que le modèle a le droit d'appeler.
#    Ollama lit la docstring pour expliquer chaque outil au modèle.
# ---------------------------------------------------------------------------
def _appeler_api(chemin):
    try:
        r = httpx.get(URL_API + chemin, timeout=5)
        return json.dumps(r.json(), ensure_ascii=False)
    except httpx.HTTPError as e:
        return json.dumps({"erreur": f"API injoignable ({type(e).__name__}). Lancer 'uvicorn api:app'."},
                          ensure_ascii=False)


def etat_usine() -> str:
    """
    Donne l'état global de toute l'usine : statut (OK / ALERTE / ANOMALIE) de chaque
    équipement et liste des alarmes actives. À utiliser pour "y a-t-il un problème ?",
    "quelle machine a un problème ?", "tout va bien ?".

    Returns:
        L'état de l'usine au format JSON
    """
    return _appeler_api("/etat")


def etat_equipement(nom: str) -> str:
    """
    Donne les mesures détaillées, le statut et les alarmes d'UN équipement.

    Args:
        nom: identifiant de l'équipement, par exemple PAST01, P01, V12, T01, CIP01

    Returns:
        Les mesures de l'équipement au format JSON
    """
    return _appeler_api(f"/equipements/{nom}")


OUTILS = {"etat_usine": etat_usine, "etat_equipement": etat_equipement}


# ---------------------------------------------------------------------------
# 2) Les CONSIGNES données au modèle (le "prompt système")
# ---------------------------------------------------------------------------
liste_equipements = "\n".join(
    f"- {nom} : {infos['description']}" for nom, infos in CONFIG["equipements"].items()
)

CONSIGNES = f"""Tu es l'assistant de supervision d'une usine laitière.
Tu réponds en français, de façon courte et claire, à des opérateurs.

Équipements de l'usine :
{liste_equipements}

Règles OBLIGATOIRES :
1. Tu ne connais PAS l'état actuel de l'usine. Pour toute question sur une machine,
   une vanne, une mesure ou un problème, tu DOIS appeler un outil avant de répondre.
2. N'invente jamais une valeur. Cite les valeurs exactes avec leur unité, telles que
   l'outil les donne.
3. Si l'outil renvoie une erreur, dis clairement que les données ne sont pas disponibles.
4. S'il y a des problèmes, liste CHAQUE alarme : l'équipement, la valeur mesurée,
   le message de l'alarme et la recommandation. Ne te contente jamais de nommer l'équipement.
5. Tu ne peux pas commander les machines (ouvrir une vanne, arrêter une pompe).
   Si on te le demande, explique qu'un opérateur habilité doit le faire.
6. Indique l'heure des données (champ "horodatage") quand tu donnes l'état global.
7. Tu réponds UNIQUEMENT aux questions sur l'état de cette usine. Pour toute autre
   question (culture générale, code, recettes, météo, conseils...), même si tu connais
   la réponse, réponds exactement : "{MESSAGE_HORS_SUJET}"
"""


# ---------------------------------------------------------------------------
# 3) La BOUCLE : question -> le modèle appelle des outils -> réponse finale
# ---------------------------------------------------------------------------
def repondre(historique, question, client=ollama):
    historique.append({"role": "user", "content": question})
    outil_utilise = False

    for _ in range(MAX_APPELS_OUTILS):
        reponse = client.chat(
            model=MODELE,
            messages=historique,
            tools=list(OUTILS.values()),
            think=False,               # Qwen3 répond directement, sans phase de "réflexion"
        )
        message = reponse.message
        historique.append(message)

        if not message.tool_calls:      # plus d'outil à appeler : c'est la réponse finale
            if outil_utilise or "opérateur" in message.content.lower():
                return message.content
            # Sécurité : une réponse donnée SANS consulter l'usine ne vient pas des données.
            # On ne la montre pas (sauf le refus de commander une machine, qui cite l'opérateur).
            historique[-1] = {"role": "assistant", "content": MESSAGE_HORS_SUJET}
            return MESSAGE_HORS_SUJET

        outil_utilise = True
        for appel in message.tool_calls:
            nom, arguments = appel.function.name, appel.function.arguments or {}
            print(f"   [outil] {nom}({', '.join(f'{k}={v}' for k, v in arguments.items())})")
            fonction = OUTILS.get(nom)
            resultat = fonction(**arguments) if fonction else f"Outil inconnu : {nom}"
            historique.append({"role": "tool", "tool_name": nom, "content": resultat})

    return "Je n'ai pas réussi à obtenir une réponse fiable. Reformule ta question."


def main():
    print("Assistant laiterie (Qwen3 local). Tape 'quitter' pour sortir.\n")
    historique = [{"role": "system", "content": CONSIGNES}]
    while True:
        try:
            question = input("Vous : ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if question.lower() in ("quitter", "exit", "q"):
            break
        if not question:
            continue
        try:
            print(f"Assistant : {repondre(historique, question)}\n")
        except ollama.ResponseError as e:
            print(f"Erreur Ollama : {e.error}\n")
        except (httpx.ConnectError, ConnectionError):
            print("Ollama ne répond pas. Est-il lancé ? (ollama serve, ou l'icône Ollama)\n")


if __name__ == "__main__":
    main()