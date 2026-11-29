"""
Interface web du chatbot de la laiterie (Streamlit).

Lancer :  streamlit run app.py
Prérequis : serveur_laiterie.py et l'API (uvicorn api:app) doivent tourner,
            ainsi qu'Ollama avec le modèle qwen3:8b.
"""
import httpx
import ollama
import streamlit as st

from chatbot import CONSIGNES, URL_API, repondre

st.set_page_config(page_title="Assistant laiterie", page_icon="🥛", layout="wide")

COULEURS = {"OK": "🟢", "ALERTE": "🟠", "ANOMALIE": "🔴"}
SUGGESTIONS = [
    "Quelle machine a un problème ?",
    "Quelle est la température du pasteurisateur ?",
    "Le CIP est dans quelle phase ?",
    "La vanne V12 est ouverte ?",
]

# --- Mémoire de la conversation (gardée entre deux clics) ---
if "historique" not in st.session_state:
    st.session_state.historique = [{"role": "system", "content": CONSIGNES}]   # pour le modèle
    st.session_state.affichage = []                                            # pour l'écran


# --- Barre latérale : état de l'usine en direct ---
with st.sidebar:
    st.header("État de l'usine")
    try:
        etat = httpx.get(f"{URL_API}/etat", timeout=3)
        if etat.status_code == 200:
            etat = etat.json()
            st.caption(f"Données de {etat['horodatage']}")
            col1, col2 = st.columns(2)
            col1.metric("Anomalies", etat["nb_anomalies"])
            col2.metric("Alertes", etat["nb_alertes"])
            for nom, statut in etat["statuts"].items():
                st.write(f"{COULEURS[statut]} **{nom}** : {statut}")
        else:
            st.error(etat.json().get("detail", "Usine injoignable."))
    except httpx.HTTPError:
        st.error("API injoignable. Lancer : uvicorn api:app")
    st.button("🔄 Rafraîchir")

    st.divider()
    if st.button("🗑️ Nouvelle conversation"):
        del st.session_state.historique
        del st.session_state.affichage
        st.rerun()


# --- Zone principale : le chat ---
st.title("🥛 Assistant de supervision")
st.caption("Laiterie virtuelle · modèle local qwen3:8b · répond uniquement sur l'état de l'usine")

for msg in st.session_state.affichage:
    with st.chat_message(msg["role"]):
        st.markdown(msg["texte"])
        if msg.get("outils"):
            st.caption("Données consultées : " + ", ".join(msg["outils"]))

# Boutons de questions rapides (seulement au début)
question = None
if not st.session_state.affichage:
    st.write("Exemples de questions :")
    colonnes = st.columns(len(SUGGESTIONS))
    for col, suggestion in zip(colonnes, SUGGESTIONS):
        if col.button(suggestion, width="stretch"):
            question = suggestion

question = st.chat_input("Posez votre question sur l'usine…") or question

if question:
    st.session_state.affichage.append({"role": "user", "texte": question})
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        with st.spinner("Consultation de l'usine…"):
            avant = len(st.session_state.historique)
            try:
                texte = repondre(st.session_state.historique, question)
            except ollama.ResponseError as e:
                texte = f"Erreur Ollama : {e.error}"
            except (httpx.ConnectError, ConnectionError):
                texte = "Ollama ne répond pas. Est-il lancé ?"
            # Quels outils le modèle a-t-il appelés pour cette question ?
            outils = [
                m["tool_name"] for m in st.session_state.historique[avant:]
                if isinstance(m, dict) and m.get("role") == "tool"
            ]
        st.markdown(texte)
        if outils:
            st.caption("Données consultées : " + ", ".join(outils))

    st.session_state.affichage.append({"role": "assistant", "texte": texte, "outils": outils})
    st.rerun()   # met aussi à jour la barre latérale