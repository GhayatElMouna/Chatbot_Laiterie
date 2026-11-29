"""
RAG sur les procédures de l'usine (100 % local avec Ollama).

1) INDEXATION  (à relancer quand on modifie un document)
       python rag.py
   - découpe chaque fichier de documents/ en sections (titres "## ...")
   - transforme chaque section en vecteur avec qwen3-embedding
   - enregistre le tout dans index_procedures.json

2) RECHERCHE   (utilisée par le chatbot)
   chercher("que faire si la pompe cavite ?")
   - transforme la question en vecteur
   - garde les sections les plus proches (similarité cosinus)
   - les reclasse avec Qwen3-Reranker, qui juge si chaque section répond à la question
"""
import json
import math
from pathlib import Path

import numpy as np
import ollama

DOSSIER_DOCUMENTS = Path("documents")
FICHIER_INDEX = Path("index_procedures.json")
MODELE_EMBEDDING = "qwen3-embedding:0.6b"
MODELE_RERANKER = "dengcao/Qwen3-Reranker-0.6B:Q8_0"
NB_CANDIDATS = 8        # sections gardées après la recherche par vecteurs
NB_RESULTATS = 3        # sections renvoyées au chatbot après le reranking
SCORE_MINIMUM = 0.2     # sous ce score du reranker, la section est jugée hors sujet
SIMILARITE_MINIMUM = 0.5  # sous cette similarité, la section est jugée hors sujet
ECART_MAXIMUM = 0.1      # on garde seulement les sections proches de la meilleure

CONSIGNE_RECHERCHE = ("Étant donné une question d'un opérateur d'usine laitière, "
                      "retrouver le passage de procédure qui y répond")


# ---------------------------------------------------------------------------
# 1) Découpage des documents en sections
# ---------------------------------------------------------------------------
def decouper(chemin):
    """Découpe un fichier Markdown en sections. Chaque section garde le titre du document."""
    lignes = chemin.read_text(encoding="utf-8").splitlines()
    titre_document = next((l[2:].strip() for l in lignes if l.startswith("# ")), chemin.stem)

    sections, titre_section, contenu = [], "Introduction", []
    for ligne in lignes:
        if ligne.startswith("# "):
            continue
        if ligne.startswith("## "):
            if "".join(contenu).strip():
                sections.append((titre_section, contenu))
            titre_section, contenu = ligne[3:].strip(), []
        else:
            contenu.append(ligne)
    if "".join(contenu).strip():
        sections.append((titre_section, contenu))

    return [
        {
            "source": chemin.name,
            "document": titre_document,
            "section": titre,
            "texte": f"{titre_document} — {titre}\n" + "\n".join(c).strip(),
        }
        for titre, c in sections
    ]


def _normaliser(vecteurs):
    v = np.array(vecteurs, dtype=np.float32)
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def construire_index():
    morceaux = []
    for chemin in sorted(DOSSIER_DOCUMENTS.glob("*.md")):
        morceaux.extend(decouper(chemin))
    if not morceaux:
        raise SystemExit(f"Aucun document trouvé dans {DOSSIER_DOCUMENTS}/")

    print(f"{len(morceaux)} sections trouvées dans {DOSSIER_DOCUMENTS}/. Calcul des vecteurs...")
    reponse = ollama.embed(model=MODELE_EMBEDDING, input=[m["texte"] for m in morceaux])
    vecteurs = _normaliser(reponse.embeddings)
    for morceau, vecteur in zip(morceaux, vecteurs):
        morceau["vecteur"] = vecteur.round(6).tolist()

    FICHIER_INDEX.write_text(json.dumps(morceaux, ensure_ascii=False), encoding="utf-8")
    print(f"Index enregistré dans {FICHIER_INDEX} ({len(morceaux)} sections, "
          f"vecteurs de dimension {len(vecteurs[0])}).")


# ---------------------------------------------------------------------------
# 2) Recherche
# ---------------------------------------------------------------------------
_index_en_memoire = None


def _charger_index():
    global _index_en_memoire
    if _index_en_memoire is None:
        if not FICHIER_INDEX.exists():
            raise FileNotFoundError("Index absent : lancer d'abord 'python rag.py'.")
        morceaux = json.loads(FICHIER_INDEX.read_text(encoding="utf-8"))
        matrice = np.array([m.pop("vecteur") for m in morceaux], dtype=np.float32)
        _index_en_memoire = (morceaux, matrice)
    return _index_en_memoire


def _score_reranker(question, texte):
    """
    Demande au reranker si le texte répond à la question.
    Renvoie la probabilité de "yes" (entre 0 et 1).
    Format de prompt prévu par le modèle Qwen3-Reranker.
    """
    prompt = (
        "<|im_start|>system\nJudge whether the Document meets the requirements based on the "
        "Query and the Instruct provided. Note that the answer can only be \"yes\" or \"no\"."
        "<|im_end|>\n<|im_start|>user\n"
        f"<Instruct>: {CONSIGNE_RECHERCHE}\n<Query>: {question}\n<Document>: {texte}"
        "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
    )
    r = ollama.generate(model=MODELE_RERANKER, prompt=prompt, raw=True,
                        logprobs=True, top_logprobs=20,
                        options={"num_predict": 1, "temperature": 0})
    if r.logprobs:
        probas = {"yes": -math.inf, "no": -math.inf}
        for candidat in r.logprobs[0].top_logprobs or []:
            mot = candidat.token.strip().lower()
            if mot in probas:
                probas[mot] = max(probas[mot], candidat.logprob)
        if probas["yes"] > -math.inf or probas["no"] > -math.inf:
            oui, non = math.exp(probas["yes"]), math.exp(probas["no"])
            return oui / (oui + non)
    # Repli si les probabilités ne sont pas disponibles : on lit simplement le mot produit
    return 1.0 if r.response.strip().lower().startswith("yes") else 0.0


def chercher(question, reranker=False):
    """Renvoie les sections de procédures les plus pertinentes pour la question."""
    morceaux, matrice = _charger_index()

    requete = f"Instruct: {CONSIGNE_RECHERCHE}\nQuery: {question}"
    vecteur = _normaliser(ollama.embed(model=MODELE_EMBEDDING, input=[requete]).embeddings)[0]
    similarites = matrice @ vecteur
    meilleurs = np.argsort(-similarites)[:NB_CANDIDATS]
    candidats = [dict(morceaux[i], similarite=round(float(similarites[i]), 3)) for i in meilleurs]

    candidats = [c for c in candidats if c["similarite"] >= SIMILARITE_MINIMUM]
    if candidats:
        meilleure = candidats[0]["similarite"]
        candidats = [c for c in candidats if c["similarite"] >= meilleure - ECART_MAXIMUM]
    if reranker:
        try:
            for c in candidats:
                c["score"] = round(_score_reranker(question, c["texte"]), 3)
            candidats.sort(key=lambda c: c["score"], reverse=True)
            candidats = [c for c in candidats if c["score"] >= SCORE_MINIMUM]
        except ollama.ResponseError as e:
            # Reranker indisponible : on garde l'ordre de la recherche par vecteurs
            print(f"   [rag] reranker indisponible ({e.error}), classement par similarité")

    return candidats[:NB_RESULTATS]


if __name__ == "__main__":
    construire_index()
    print("\nTest de recherche :")
    for q in ["Que faire si la pompe cavite ?", "Que faire du lait dérivé ?", "Donne-moi une recette de couscous"]:
        print(f"\n> {q}")
        for r in chercher(q):
            print(f"   {r['similarite']}  {r['source']} — {r['section']}")
