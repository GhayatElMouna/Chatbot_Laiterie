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


# --- État de l'usine et alarmes, mis à jour automatiquement toutes les 5 s ---
def lire_etat():
    """Renvoie (état de l'usine, message d'erreur)."""
    try:
        reponse = httpx.get(f"{URL_API}/etat", timeout=3)
        if reponse.status_code == 200:
            return reponse.json(), None
        return None, reponse.json().get("detail", "Usine injoignable.")
    except httpx.HTTPError:
        return None, "API injoignable. Lancer : uvicorn api:app"


def premiere_phrase(message):
    return message.split(". ")[0].rstrip(".") + "."


@st.fragment(run_every="5s")
def etat_en_direct():
    etat, erreur = lire_etat()
    if erreur:
        st.error(erreur)
        return
    st.caption(f"Données de {etat['horodatage']} · mise à jour toutes les 5 s")
    col1, col2 = st.columns(2)
    col1.metric("Anomalies", etat["nb_anomalies"])
    col2.metric("Alertes", etat["nb_alertes"])
    for nom, statut in etat["statuts"].items():
        st.write(f"{COULEURS[statut]} **{nom}** : {statut}")


@st.fragment(run_every="5s")
def bandeau_alarmes():
    """Bandeau en haut de la page + notification (toast) pour chaque nouvelle alarme."""
    etat, _ = lire_etat()
    if not etat:
        return
    vues = st.session_state.setdefault("alarmes_notifiees", set())
    actuelles = set()
    for alarme in sorted(etat["alarmes"], key=lambda a: a["niveau"] != "ANOMALIE"):
        cle = (alarme["equipement"], alarme["niveau"])
        actuelles.add(cle)
        origine = " · modèle statistique" if alarme.get("origine") == "modele_statistique" else ""
        texte = f"**{alarme['equipement']}** — {premiere_phrase(alarme['message'])}{origine}"
        if alarme["niveau"] == "ANOMALIE":
            st.error(texte, icon="🔴")
        else:
            st.warning(texte, icon="🟠")
        if cle not in vues:
            st.toast(f"{alarme['niveau']} sur {alarme['equipement']}",
                     icon="🔴" if alarme["niveau"] == "ANOMALIE" else "🟠")
    st.session_state.alarmes_notifiees = actuelles


# --- Barre latérale : état de l'usine en direct ---
with st.sidebar:
    st.header("État de l'usine")
    etat_en_direct()

    st.divider()
    if st.button("🗑️ Nouvelle conversation"):
        del st.session_state.historique
        del st.session_state.affichage
        st.rerun()


# --- Zone principale : le chat ---
st.title("🥛 Assistant de supervision")
st.caption("Laiterie virtuelle · modèle local qwen3:8b · répond uniquement sur l'état de l'usine")
bandeau_alarmes()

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