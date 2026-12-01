"""
Surveillance statistique multi-équipements (T² de Hotelling).

Même méthode que l'étude sur données réelles (ml/etude_skab.py) et que le notebook
multi-équipements, appliquée en direct à plusieurs machines :

  1. APPRENTISSAGE (au démarrage de l'API, quelques secondes) : le simulateur produit
     trois journées de fonctionnement NORMAL (production, nettoyage CIP, arrêt) pour
     apprendre, et une quatrième pour fixer les seuils. Chaque couple
     (équipement, mode) a sa propre référence : moyenne, variabilité, corrélations.
  2. SURVEILLANCE (chaque seconde) : pour chaque équipement, distance entre l'état
     actuel et SA référence dans le mode en cours. Au-dessus du seuil pendant
     plusieurs secondes : ALERTE, avec les variables responsables.

Équipements surveillés :
  - P01, P02 : pompes (vibration, courant, débit)
  - PAST01   : échangeur du pasteurisateur. Variables calculées :
               résidu d'un modèle thermique (méthode de la thèse NTNU / Equinor :
               on prédit la température de sortie de l'eau chaude, l'écart révèle
               l'encrassement que la régulation masque) et pertes de charge / débit²
  - V20      : vanne de routage (temps d'ouverture et de fermeture, débits vanne
               ouverte et fermée, mesurés à chaque manœuvre par sa tête de commande)

Intérêt : les règles utilisent des seuils génériques (ISO 10816-3, 72 °C...). Le modèle
a appris le comportement propre à CHAQUE machine : il repère une usure, un encrassement
ou une fuite avant que les seuils soient atteints (maintenance prédictive).
"""
from collections import deque

import numpy as np
from sklearn.covariance import LedoitWolf

from simulateur import Usine

MODES_SURVEILLES = ("production", "cip")
DUREE_TRANSITION = 120             # s après un démarrage ou un changement de mode : pas de verdict
PROGRAMME_NORMAL = [("production", 2400), ("cip", 1200), ("arret", 300), ("production", 1800)]
GRAINES_APPRENTISSAGE, GRAINE_CALIBRATION = (10, 13, 14), 11
QUANTILE_SEUIL, MARGE_SEUIL = 0.995, 1.5

# Modèle thermique de l'échangeur (« modèle A » de la thèse) : entrées -> T eau chaude sortie
ENTREES_THERMIQUES = [("PAST01", "T_eau_chaude_entree"), ("PAST01", "T_lait_entree"),
                      ("PAST01", "TT_sortie"), ("PAST01", "Debit")]

EQUIPEMENTS = {
    "P01": {"type": "pompe", "lissage": 10, "persistance": 10,
            "variables": {"vibration": ("P01", "Vibration"), "courant": ("P01", "Courant"),
                          "débit": ("PAST01", "Debit")}},
    "P02": {"type": "pompe", "lissage": 10, "persistance": 10,
            "variables": {"vibration": ("P02", "Vibration"), "courant": ("P02", "Courant"),
                          "débit": ("P02", "Debit")}},
    "PAST01": {"type": "echangeur", "lissage": 10, "persistance": 10,
               "variables": {"résidu thermique": "residu", "perte de charge côté lait": "k_lait",
                             "perte de charge côté eau chaude": "k_eau"}},
    "V20": {"type": "vanne", "lissage": 1, "persistance": 60,
            "variables": {"temps d'ouverture": ("V20", "Temps_ouverture"),
                          "temps de fermeture": ("V20", "Temps_fermeture"),
                          "débit vanne ouverte": ("V20", "Debit_ouvert"),
                          "débit vanne fermée": ("V20", "Debit_ferme")}},
}

UNITES = {"vibration": "mm/s", "courant": "A", "débit": "L/h", "résidu thermique": "°C",
          "perte de charge côté lait": "kPa", "perte de charge côté eau chaude": "kPa",
          "temps d'ouverture": "s", "temps de fermeture": "s", "débit vanne ouverte": "L/h",
          "débit vanne fermée": "L/h"}


class DetecteurT2:
    """T² de Hotelling : référence normale (moyenne, covariance Ledoit-Wolf) et seuil calibré."""

    def fit(self, X, X_calibration, lissage=1):
        self.moyenne = X.mean(axis=0)
        self.ecart_type = X.std(axis=0) + 1e-9
        self.precision = LedoitWolf().fit((X - self.moyenne) / self.ecart_type).precision_
        # Seuil fixé sur une journée normale DIFFÉRENTE, avec le même lissage qu'en surveillance
        brut = self.score(X_calibration)
        lisse = [np.median(brut[max(0, i - lissage + 1): i + 1]) for i in range(len(brut))]
        self.seuil = float(np.quantile(lisse, QUANTILE_SEUIL) * MARGE_SEUIL)
        return self

    def score(self, X):
        Z = (np.atleast_2d(X) - self.moyenne) / self.ecart_type
        return np.einsum("ij,jk,ik->i", Z, self.precision, Z)

    def contributions(self, x):
        z = (np.asarray(x, dtype=float) - self.moyenne) / self.ecart_type
        part = z * (self.precision @ z)
        return part / (part.sum() + 1e-12), z


class SurveillanceEquipements:
    def __init__(self, config):
        self.config = config
        journees = [self._journee(g) for g in GRAINES_APPRENTISSAGE]
        calibration = self._journee(GRAINE_CALIBRATION)

        # 1) Modèle thermique de l'échangeur, un par mode (régression linéaire)
        self.modeles_thermiques = {}
        for mode in MODES_SURVEILLES:
            lignes = [m for j in journees for m in j if m["mode"] == mode]
            A = np.array([[m[c] for c in ENTREES_THERMIQUES] + [1.0] for m in lignes])
            y = np.array([m[("PAST01", "T_eau_chaude_sortie")] for m in lignes])
            self.modeles_thermiques[mode] = np.linalg.lstsq(A, y, rcond=None)[0]

        # 2) Un détecteur T² par équipement et par mode
        self.modeles = {}
        for equip in EQUIPEMENTS:
            for mode in MODES_SURVEILLES:
                X = np.array([self._variables(equip, m) for j in journees for m in j if m["mode"] == mode])
                Xc = np.array([self._variables(equip, m) for m in calibration if m["mode"] == mode])
                self.modeles[(equip, mode)] = DetecteurT2().fit(X, Xc, EQUIPEMENTS[equip]["lissage"])

        self._derniers = {e: deque(maxlen=EQUIPEMENTS[e]["lissage"]) for e in EQUIPEMENTS}
        self._au_dessus = {e: 0 for e in EQUIPEMENTS}
        self._mode = None
        self.etat = {e: self._etat_vide(e, "démarrage") for e in EQUIPEMENTS}

    # ------------------------------------------------------------------ apprentissage
    def _journee(self, graine):
        """Une journée normale simulée (aucune panne). Renvoie une liste de mesures par seconde."""
        usine, lignes = Usine(self.config, graine=graine), []
        for mode, duree in PROGRAMME_NORMAL:
            for _ in range(duree):
                usine.pas(set(), mode)
                m = usine.mesures()
                if m[("LIGNE", "Duree_mode")] > DUREE_TRANSITION and mode in MODES_SURVEILLES:
                    m["mode"] = mode
                    lignes.append(m)
        return lignes

    def _variables(self, equip, m):
        """Vecteur des variables surveillées pour un équipement (mesures brutes ou calculées)."""
        if EQUIPEMENTS[equip]["type"] == "echangeur":
            coef = self.modeles_thermiques[m["mode"]]
            prevu = float(np.dot([m[c] for c in ENTREES_THERMIQUES] + [1.0], coef))
            debit_lait = max(m[("PAST01", "Debit")], 1000) / 12000
            debit_eau = max(m[("PAST01", "Debit_eau_chaude")], 1000) / 16200
            calcul = {"residu": m[("PAST01", "T_eau_chaude_sortie")] - prevu,
                      "k_lait": m[("PAST01", "dP_lait")] / debit_lait ** 2,
                      "k_eau": m[("PAST01", "dP_eau_chaude")] / debit_eau ** 2}
            return [calcul[v] for v in EQUIPEMENTS[equip]["variables"].values()]
        return [float(m[c]) for c in EQUIPEMENTS[equip]["variables"].values()]

    # ------------------------------------------------------------------ surveillance
    def _etat_vide(self, equip, raison):
        return {"type": EQUIPEMENTS[equip]["type"], "mode": raison, "score": None, "seuil": None,
                "anormal": False, "variables_principales": {}}

    def mettre_a_jour(self, mesures):
        """Appelé chaque seconde avec les mesures de l'usine."""
        mode = mesures.get(("LIGNE", "Mode"))
        duree = mesures.get(("LIGNE", "Duree_mode")) or 0
        if mode != self._mode:                                   # nouveau mode : on repart de zéro
            self._mode = mode
            for e in EQUIPEMENTS:
                self._derniers[e].clear()
                self._au_dessus[e] = 0
        for equip, profil in EQUIPEMENTS.items():
            if mode not in MODES_SURVEILLES or duree <= DUREE_TRANSITION:
                self._derniers[equip].clear()
                self._au_dessus[equip] = 0
                raison = "arrêt : pas de surveillance" if mode == "arret" else "transition : pas de verdict"
                self.etat[equip] = self._etat_vide(equip, raison)
                continue
            m = dict(mesures, mode=mode)
            try:
                x = self._variables(equip, m)
            except (KeyError, TypeError):
                self.etat[equip] = self._etat_vide(equip, "mesures incomplètes")
                continue
            modele = self.modeles[(equip, mode)]
            self._derniers[equip].append(float(modele.score([x])[0]))
            score = float(np.median(self._derniers[equip]))
            self._au_dessus[equip] = self._au_dessus[equip] + 1 if score > modele.seuil else 0
            parts, z = modele.contributions(x)
            noms = list(profil["variables"])
            ordre = np.argsort(-parts)
            self.etat[equip] = {
                "type": profil["type"], "mode": mode,
                "score": round(score, 2), "seuil": round(modele.seuil, 2),
                "anormal": self._au_dessus[equip] >= profil["persistance"],
                "variables_principales": {
                    noms[i]: {"part": f"{parts[i]:.0%}", "valeur": round(x[i], 2),
                              "normale": round(float(modele.moyenne[i]), 2),
                              "ecart_types": round(float(z[i]), 1)}
                    for i in ordre[:2] if parts[i] > 0.1},
            }
        return self.etat

    def alarmes(self):
        """Une ALERTE par équipement dont le comportement s'écarte de sa référence."""
        resultat = []
        for equip, etat in self.etat.items():
            if not etat["anormal"]:
                continue
            details = ", ".join(
                f"{nom} {v['valeur']} {UNITES.get(nom, '')} (normal ≈ {v['normale']}, "
                f"{'+' if v['ecart_types'] > 0 else ''}{v['ecart_types']} écarts-types)"
                for nom, v in etat["variables_principales"].items()) or "combinaison inhabituelle des mesures"
            debut = (f"Comportement inhabituel de {equip} détecté par le modèle statistique "
                     f"(score {etat['score']}, seuil {etat['seuil']}, mode {etat['mode']}) : {details}. "
                     f"Les seuils de sécurité ne sont pas dépassés, mais ")
            fin = {
                "pompe": "la pompe s'écarte de son fonctionnement normal appris : signe possible d'usure "
                         "(roulements, alignement, roue). Planifier une inspection.",
                "echangeur": "l'échangeur s'écarte de son fonctionnement normal appris : signe possible "
                             "d'encrassement des plaques, masqué par la régulation de l'eau chaude. "
                             "Planifier un contrôle de l'échangeur et vérifier l'efficacité du nettoyage CIP.",
                "vanne": "les manœuvres de la vanne s'écartent de la normale : signe possible d'usure de "
                         "l'actionneur ou de fuite du siège. Planifier un contrôle de la vanne.",
            }[etat["type"]]
            resultat.append({"equipement": equip, "niveau": "ALERTE", "message": debut + fin,
                             "origine": "modele_statistique"})
        return resultat
