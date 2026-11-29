"""
Détecteur d'anomalies statistique (T² de Hotelling) pour la pompe P01.

Même méthode que l'étude sur données réelles (ml/etude_skab.py), appliquée en direct :
  1. APPRENTISSAGE : le détecteur observe 20 minutes de fonctionnement NORMAL de l'usine
     (générées par le simulateur, sans aucune panne) et apprend la moyenne, la variabilité
     et les corrélations de trois mesures liées à P01 ;
  2. SURVEILLANCE : chaque seconde, il calcule la distance entre l'état actuel et ce
     fonctionnement normal. Au-dessus du seuil appris, il lève une ALERTE.

Intérêt : les règles utilisent des seuils génériques (ISO 10816-3 : 2,8 mm/s). Le détecteur,
lui, a appris le comportement propre à CETTE pompe : il repère une usure progressive
bien avant que les seuils génériques soient atteints (maintenance prédictive).
"""
from collections import deque

import numpy as np

from simulateur import Usine

VARIABLES = [("P01", "Vibration"), ("P01", "Courant"), ("PAST01", "Debit")]
LIBELLES = {("P01", "Vibration"): "vibration de P01", ("P01", "Courant"): "courant de P01",
            ("PAST01", "Debit"): "débit envoyé au pasteurisateur"}
SECONDES_APPRENTISSAGE = 1200
FENETRE_LISSAGE = 10          # médiane sur 10 s : ignore les pics isolés
QUANTILE_SEUIL = 0.995
MARGE_SEUIL = 1.5


class DetecteurP01:
    def __init__(self, config):
        # 1) Générer du fonctionnement normal avec le simulateur (aucune panne)
        usine = Usine(config)
        normal = []
        for _ in range(SECONDES_APPRENTISSAGE + 60):
            usine.pas(set())
            normal.append([usine.mesures()[v] for v in VARIABLES])
        X = np.array(normal[60:])             # on ignore la première minute (mise en régime)

        # 2) Apprendre le comportement normal
        self.moyenne = X.mean(axis=0)
        self.ecart_type = X.std(axis=0)
        self.inverse_cov = np.linalg.pinv(np.cov(X.T))

        # 3) Seuil = 99,5e centile des scores normaux lissés, avec une marge
        brut = self._score_brut(X)
        lisse = [np.median(brut[max(0, i - FENETRE_LISSAGE + 1): i + 1]) for i in range(len(brut))]
        self.seuil = float(np.quantile(lisse, QUANTILE_SEUIL) * MARGE_SEUIL)

        self._derniers = deque(maxlen=FENETRE_LISSAGE)
        self.etat = {"score": None, "seuil": round(self.seuil, 2), "anormal": False, "ecarts": {}}

    def _score_brut(self, X):
        ecart = np.atleast_2d(X) - self.moyenne
        return np.einsum("ij,jk,ik->i", ecart, self.inverse_cov, ecart)

    def mettre_a_jour(self, mesures):
        """Appelé chaque seconde avec les mesures de l'usine."""
        if any(not isinstance(mesures.get(v), (int, float)) for v in VARIABLES):
            return self.etat
        x = np.array([mesures[v] for v in VARIABLES], dtype=float)
        self._derniers.append(float(self._score_brut(x)[0]))
        score = float(np.median(self._derniers))
        ecarts = (x - self.moyenne) / self.ecart_type          # en nombre d'écarts-types
        self.etat = {
            "score": round(score, 2),
            "seuil": round(self.seuil, 2),
            "anormal": score > self.seuil,
            "ecarts": {f"{e}.{c}": round(float(z), 1) for (e, c), z in zip(VARIABLES, ecarts)},
            "valeurs": {f"{e}.{c}": round(float(v), 2) for (e, c), v in zip(VARIABLES, x)},
        }
        return self.etat

    def alarme(self):
        """Renvoie une alarme lisible si le comportement est anormal, sinon None."""
        if not self.etat["anormal"]:
            return None
        ecarts = sorted(self.etat["ecarts"].items(), key=lambda kv: abs(kv[1]), reverse=True)
        details = ", ".join(
            f"{LIBELLES[tuple(nom.split('.'))]} {self.etat['valeurs'][nom]} "
            f"({'+' if z > 0 else ''}{z} écarts-types)"
            for nom, z in ecarts if abs(z) >= 2
        ) or "combinaison inhabituelle des mesures"
        return {
            "equipement": "P01",
            "niveau": "ALERTE",
            "message": (f"Comportement inhabituel détecté par le modèle statistique "
                        f"(score {self.etat['score']}, seuil {self.etat['seuil']}) : {details}. "
                        f"Les seuils de sécurité ne sont pas encore dépassés, mais la pompe "
                        f"s'écarte de son fonctionnement normal appris : signe possible d'usure "
                        f"(roulements, alignement, roue). Planifier une inspection."),
            "origine": "modele_statistique",
        }
