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
import re

import httpx
import ollama
import yaml

from rag import chercher

MODELE = "qwen3:8b"
URL_API = "http://127.0.0.1:8000"
MAX_APPELS_OUTILS = 5

MESSAGE_HORS_SUJET = (
    "Je ne connais pas la réponse : je suis l'assistant de supervision de l'usine et je "
    "réponds uniquement aux questions sur l'état des équipements (pasteurisateur, pompes, "
    "vannes, cuves, CIP), sur les problèmes en cours et sur les procédures de l'usine."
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
        L'état de l'usine au format JSON, avec les procédures liées aux alarmes
    """
    resultat = json.loads(_appeler_api("/etat"))
    alarmes = resultat.get("alarmes") if isinstance(resultat, dict) else None
    if alarmes:
        # Pour chaque alarme, on joint la procédure la plus pertinente (une seule par fichier)
        procedures, deja_vues = [], set()
        try:
            for alarme in alarmes:
                for p in chercher(alarme["message"])[:1]:
                    if p["source"] not in deja_vues:
                        deja_vues.add(p["source"])
                        procedures.append({"source": p["source"], "section": p["section"],
                                           "texte": p["texte"]})
        except FileNotFoundError:
            pass
        if procedures:
            resultat["procedures"] = procedures
    return json.dumps(resultat, ensure_ascii=False)


def etat_equipement(nom: str) -> str:
    """
    Donne les mesures détaillées, le statut et les alarmes d'UN équipement.

    Args:
        nom: identifiant de l'équipement, par exemple PAST01, P01, V12, T01, CIP01

    Returns:
        Les mesures de l'équipement au format JSON, et les procédures liées à ses alarmes
    """
    resultat = json.loads(_appeler_api(f"/equipements/{nom}"))
    alarmes = resultat.get("alarmes") if isinstance(resultat, dict) else None
    if alarmes:
        # L'équipement a un problème : on joint directement les procédures correspondantes
        try:
            passages = chercher(" ".join(a["message"] for a in alarmes))
            resultat["procedures"] = [
                {"source": p["source"], "section": p["section"], "texte": p["texte"]} for p in passages
            ]
        except FileNotFoundError:
            pass
    return json.dumps(resultat, ensure_ascii=False)


def chercher_procedure(question: str) -> str:
    """
    Cherche dans les procédures et fiches de l'usine (dépannage, CIP, pasteurisation,
    HACCP, sécurité, rôle des équipements). À utiliser pour "que faire si...",
    "comment faire...", "pourquoi...", "à quoi sert...".

    Args:
        question: la question de l'opérateur, reformulée si besoin

    Returns:
        Les passages de procédures les plus pertinents, avec leur fichier source
    """
    try:
        resultats = chercher(question)
    except FileNotFoundError:
        return json.dumps({"erreur": "Index des procédures absent. Lancer 'python rag.py'."},
                          ensure_ascii=False)
    if not resultats:
        return json.dumps({"resultat": "Aucune procédure ne correspond à cette question."},
                          ensure_ascii=False)
    return json.dumps(
        [{"source": r["source"], "section": r["section"], "texte": r["texte"]} for r in resultats],
        ensure_ascii=False,
    )


def historique(equipement: str, capteur: str, minutes: int = 15) -> str:
    """
    Donne l'évolution PASSÉE d'un capteur : tendance, minimum, maximum, et depuis quand
    la valeur est hors de sa plage normale. À utiliser pour "depuis quand ?",
    "ça monte ?", "évolution", "tendance", "ces dernières minutes".

    Args:
        equipement: identifiant de l'équipement, par exemple PAST01, P01, V12, T01, CIP01
        capteur: nom du capteur, par exemple TT_sortie, Debit, Vibration, Courant, Temperature, Position, Phase
        minutes: durée à analyser, en minutes (15 par défaut)

    Returns:
        Le résumé de l'historique au format JSON
    """
    return _appeler_api(f"/historique/{equipement}/{capteur}?minutes={int(minutes)}")


OUTILS = {"etat_usine": etat_usine, "etat_equipement": etat_equipement,
          "chercher_procedure": chercher_procedure, "historique": historique}


# ---------------------------------------------------------------------------
# 2) Les CONSIGNES données au modèle (le "prompt système")
# ---------------------------------------------------------------------------
liste_equipements = "\n".join(
    f"- {nom} : {infos['description']} (capteurs : {', '.join(infos['capteurs'])})"
    for nom, infos in CONFIG["equipements"].items()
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
7. Pour une question sur QUOI FAIRE ou COMMENT FAIRE (dépannage, procédure, CIP, HACCP,
   sécurité, rôle d'un équipement), appelle l'outil chercher_procedure. Réponds uniquement
   avec le contenu renvoyé, et termine par la source, par exemple : (source : procedure_cip.md).
   Si aucune procédure ne correspond, dis-le, sans inventer.
   Si la question porte sur un problème en cours, consulte l'état de l'usine ou de l'équipement :
   le résultat contient aussi les procédures liées aux alarmes (champ "procedures") :
   donne alors le problème, PUIS les étapes de la procédure, PUIS la source.
   Ne cite JAMAIS une source qui n'apparaît pas dans un résultat d'outil.
   Ne donne des étapes à suivre QUE si elles viennent d'une procédure renvoyée par un outil ;
   sinon, donne seulement la recommandation contenue dans le message de l'alarme.
8. Pour une question sur le PASSÉ (depuis quand, tendance, évolution, "ça monte ?"),
   appelle l'outil historique. Donne la tendance, le minimum, le maximum et, si la valeur
   est anormale, depuis quand (champ "hors_plage_depuis").
9. Tu réponds UNIQUEMENT aux questions sur cette usine et ses procédures. Pour toute autre
10. Écris en français correct. « Équipement » est masculin : écris « tous les équipements », jamais « toutes les équipements ».
   question (culture générale, code, recettes, météo, conseils...), même si tu connais
   la réponse, réponds exactement : "{MESSAGE_HORS_SUJET}"
"""


# ---------------------------------------------------------------------------
# 3) Contrôle des sources citées
# ---------------------------------------------------------------------------
def _verifier_sources(texte, resultats_outils):
    """Supprime toute mention '(source : xxx.md)' qui ne vient pas d'un résultat d'outil."""
    sources_valides = set(re.findall(r'"source": "([^"]+)"', " ".join(resultats_outils)))

    def remplacer(m):
        noms = [n.strip() for n in re.split(r"[,;]| et ", m.group(1)) if n.strip()]
        gardes = [n for n in noms if n in sources_valides]
        return f"(source : {', '.join(gardes)})" if gardes else ""

    return re.sub(r"\(sources? ?: ?([^)]*)\)", remplacer, texte).strip()


# ---------------------------------------------------------------------------
# 4) La BOUCLE : question -> le modèle appelle des outils -> réponse finale
# ---------------------------------------------------------------------------
def repondre(historique, question, client=ollama):
    # Nettoie les puces copiées-collées ("• ", "- ", "* ") au début de la question
    question = question.strip().lstrip("•-*· ").strip()
    # Chaque question repart des consignes seules : le modèle ne peut pas recopier une
    # ancienne réponse (périmée), il doit consulter l'usine à nouveau.
    messages = [historique[0], {"role": "user", "content": question}]
    historique.append({"role": "user", "content": question})

    def terminer(texte):
        historique.append({"role": "assistant", "content": texte})
        return texte

    outil_utilise = False
    relance_faite = False
    procedures_forcees = False
    resultats_outils = []

    for _ in range(MAX_APPELS_OUTILS + 2):
        reponse = client.chat(
            model=MODELE,
            messages=messages,
            tools=list(OUTILS.values()),
            think=False,               # Qwen3 répond directement, sans phase de "réflexion"
        )
        message = reponse.message
        messages.append(message)

        if not message.tool_calls:      # plus d'outil à appeler : c'est la réponse finale
            texte = message.content or ""
            if outil_utilise or "opérateur" in texte.lower():
                return terminer(_verifier_sources(texte, resultats_outils))
            if not relance_faite:
                # Le modèle a répondu sans consulter l'usine : on lui demande de vérifier.
                relance_faite = True
                messages.pop()
                messages.append({"role": "system", "content": (
                    "Rappel : les données de l'usine changent en permanence. Pour répondre à "
                    "cette question, appelle un outil pour obtenir des données à jour, même si "
                    "la même question a déjà été posée. Pour une question sur QUOI FAIRE ou "
                    "COMMENT FAIRE (lait dérivé, CIP, panne...), appelle chercher_procedure. "
                    "Si la question ne concerne ni l'usine ni ses procédures, "
                    f"réponds exactement : \"{MESSAGE_HORS_SUJET}\"")})
                continue
            if not procedures_forcees:
                # Dernier filet de sécurité : le programme cherche lui-même dans les procédures.
                # Si un passage correspond, le modèle doit répondre avec ; sinon, c'est hors sujet.
                procedures_forcees = True
                resultat = chercher_procedure(question)
                if '"source"' in resultat:
                    messages.pop()
                    resultats_outils.append(resultat)
                    historique.append({"role": "tool", "tool_name": "chercher_procedure",
                                       "content": resultat})
                    outil_utilise = True
                    messages.append({"role": "system", "content": (
                        "Passages des procédures de l'usine correspondant à la question : "
                        f"{resultat}\nRéponds à la question UNIQUEMENT avec ce contenu, "
                        "et termine par la source.")})
                    continue
            # Sécurité : une réponse donnée SANS consulter l'usine ne vient pas des données.
            return terminer(MESSAGE_HORS_SUJET)

        outil_utilise = True
        for appel in message.tool_calls:
            nom, arguments = appel.function.name, appel.function.arguments or {}
            print(f"   [outil] {nom}({', '.join(f'{k}={v}' for k, v in arguments.items())})")
            fonction = OUTILS.get(nom)
            resultat = fonction(**arguments) if fonction else f"Outil inconnu : {nom}"
            resultats_outils.append(resultat)
            messages.append({"role": "tool", "tool_name": nom, "content": resultat})
            historique.append({"role": "tool", "tool_name": nom, "content": resultat})

    return terminer("Je n'ai pas réussi à obtenir une réponse fiable. Reformule ta question.")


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
