"""
RAG sur les procédures de l'usine (100 % local : Ollama + Qdrant).

1) INDEXATION  (à relancer quand on modifie un document)
       python rag.py
   - découpe chaque fichier de documents/ en sections (titres "## ...")
   - transforme chaque section en vecteur avec qwen3-embedding
   - enregistre les vecteurs dans la base vectorielle Qdrant (collection "procedures")
   - garde une copie dans index_procedures.json (secours si Qdrant est arrêté)

2) RECHERCHE   (utilisée par le chatbot)
   chercher("que faire si la pompe cavite ?")
   - transforme la question en vecteur
   - Qdrant renvoie les sections les plus proches (similarité cosinus)
   - si Qdrant est indisponible : même recherche en mémoire avec NumPy
"""
import json
import os
import time
from pathlib import Path

import numpy as np
import ollama
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

DOSSIER_DOCUMENTS = Path("documents")
FICHIER_INDEX = Path("index_procedures.json")
MODELE_EMBEDDING = "qwen3-embedding:0.6b"
QDRANT_URL = os.getenv("QDRANT_URL", "http://127.0.0.1:6433")
COLLECTION = "procedures"

NB_CANDIDATS = 8          # sections demandées à la recherche par vecteurs
NB_RESULTATS = 3          # sections renvoyées au chatbot
SIMILARITE_MINIMUM = 0.5  # sous cette similarité, la section est jugée hors sujet
ECART_MAXIMUM = 0.1       # on ne garde que les sections proches de la meilleure
NOUVEL_ESSAI_QDRANT = 30  # secondes avant de réessayer Qdrant après un échec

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


# ---------------------------------------------------------------------------
# 2) Base vectorielle Qdrant
# ---------------------------------------------------------------------------
_client = None


def _qdrant():
    global _client
    if _client is None:
        _client = QdrantClient(url=QDRANT_URL, timeout=3, check_compatibility=False)
    return _client


def _envoyer_dans_qdrant(morceaux, vecteurs):
    """(Re)crée la collection et y enregistre toutes les sections avec leur vecteur."""
    client = _qdrant()
    if client.collection_exists(COLLECTION):
        client.delete_collection(COLLECTION)
    client.create_collection(
        COLLECTION,
        vectors_config=VectorParams(size=len(vecteurs[0]), distance=Distance.COSINE),
    )
    client.upsert(
        COLLECTION,
        points=[PointStruct(id=i, vector=[float(x) for x in v], payload=m)
                for i, (m, v) in enumerate(zip(morceaux, vecteurs))],
        wait=True,
    )


def construire_index():
    morceaux = []
    for chemin in sorted(DOSSIER_DOCUMENTS.glob("*.md")):
        morceaux.extend(decouper(chemin))
    if not morceaux:
        raise SystemExit(f"Aucun document trouvé dans {DOSSIER_DOCUMENTS}/")

    print(f"{len(morceaux)} sections trouvées dans {DOSSIER_DOCUMENTS}/. Calcul des vecteurs...")
    reponse = ollama.embed(model=MODELE_EMBEDDING, input=[m["texte"] for m in morceaux])
    vecteurs = _normaliser(reponse.embeddings)

    # Copie de secours (utilisée si Qdrant est arrêté)
    copie = [dict(m, vecteur=v.round(6).tolist()) for m, v in zip(morceaux, vecteurs)]
    FICHIER_INDEX.write_text(json.dumps(copie, ensure_ascii=False), encoding="utf-8")
    print(f"Copie de secours enregistrée dans {FICHIER_INDEX} "
          f"(vecteurs de dimension {len(vecteurs[0])}).")

    try:
        _envoyer_dans_qdrant(morceaux, vecteurs)
        print(f"Collection Qdrant '{COLLECTION}' créée : {len(morceaux)} sections ({QDRANT_URL}).")
    except Exception as e:
        print(f"!! Qdrant indisponible ({type(e).__name__}) : seule la copie de secours est à jour.")


# ---------------------------------------------------------------------------
# 3) Recherche
# ---------------------------------------------------------------------------
_index_en_memoire = None
_qdrant_pret = False
_dernier_echec = -NOUVEL_ESSAI_QDRANT
dernier_moteur = None   # "qdrant" ou "numpy" : moteur utilisé par la dernière recherche


def _charger_index():
    global _index_en_memoire
    if _index_en_memoire is None:
        if not FICHIER_INDEX.exists():
            raise FileNotFoundError("Index absent : lancer d'abord 'python rag.py'.")
        morceaux = json.loads(FICHIER_INDEX.read_text(encoding="utf-8"))
        matrice = np.array([m.pop("vecteur") for m in morceaux], dtype=np.float32)
        _index_en_memoire = (morceaux, matrice)
    return _index_en_memoire


def _qdrant_disponible():
    """Vérifie Qdrant au premier appel ; recharge la collection si elle est absente ou incomplète."""
    global _qdrant_pret, _dernier_echec
    if _qdrant_pret:
        return True
    if time.monotonic() - _dernier_echec < NOUVEL_ESSAI_QDRANT:
        return False
    try:
        client = _qdrant()
        morceaux, matrice = _charger_index()
        if (not client.collection_exists(COLLECTION)
                or client.count(COLLECTION).count != len(morceaux)):
            _envoyer_dans_qdrant(morceaux, matrice)
        _qdrant_pret = True
    except Exception as e:
        print(f"   [rag] Qdrant indisponible ({type(e).__name__}) : recherche en mémoire")
        _dernier_echec = time.monotonic()
    return _qdrant_pret


def _chercher_qdrant(vecteur):
    global _qdrant_pret, _dernier_echec
    try:
        points = _qdrant().query_points(
            COLLECTION, query=[float(x) for x in vecteur], limit=NB_CANDIDATS, with_payload=True,
        ).points
        return [dict(p.payload, similarite=round(float(p.score), 3)) for p in points]
    except Exception as e:
        print(f"   [rag] Qdrant indisponible ({type(e).__name__}) : recherche en mémoire")
        _qdrant_pret, _dernier_echec = False, time.monotonic()
        return None


def _chercher_numpy(vecteur):
    morceaux, matrice = _charger_index()
    similarites = matrice @ vecteur
    meilleurs = np.argsort(-similarites)[:NB_CANDIDATS]
    return [dict(morceaux[i], similarite=round(float(similarites[i]), 3)) for i in meilleurs]


def chercher(question):
    """Renvoie les sections de procédures les plus pertinentes pour la question."""
    global dernier_moteur
    requete = f"Instruct: {CONSIGNE_RECHERCHE}\nQuery: {question}"
    vecteur = _normaliser(ollama.embed(model=MODELE_EMBEDDING, input=[requete]).embeddings)[0]

    candidats = _chercher_qdrant(vecteur) if _qdrant_disponible() else None
    dernier_moteur = "qdrant" if candidats is not None else "numpy"
    if candidats is None:
        candidats = _chercher_numpy(vecteur)

    candidats = [c for c in candidats if c["similarite"] >= SIMILARITE_MINIMUM]
    if candidats:
        meilleure = candidats[0]["similarite"]
        candidats = [c for c in candidats if c["similarite"] >= meilleure - ECART_MAXIMUM]
    return candidats[:NB_RESULTATS]


if __name__ == "__main__":
    construire_index()
    print("\nTest de recherche :")
    for q in ["Que faire si la pompe cavite ?", "Que faire du lait dérivé ?",
              "Donne-moi une recette de couscous"]:
        resultats = chercher(q)
        print(f"\n> {q}   [moteur : {dernier_moteur}]")
        for r in resultats:
            print(f"   {r['similarite']}  {r['source']} — {r['section']}")
        if not resultats:
            print("   (aucune procédure pertinente)")
