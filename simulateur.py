"""
Simulateur physique de la laiterie virtuelle.

Ce fichier ne connaît rien à OPC UA : il calcule seulement, seconde après
seconde, l'état "réel" de l'usine (températures, vibrations, vannes...)
en fonction des pannes actives et du mode de la ligne (production, CIP, arrêt).
Le serveur OPC UA se contente ensuite d'afficher ces valeurs.
"""
import math
import random

# Cycle CIP : (nom de la phase, durée en secondes, température cible °C, conductivité cible mS/cm)
# Durées raccourcies pour la démo (dans une vraie usine : plusieurs minutes par phase)
PHASES_CIP = [
    ("prerincage", 20, 45.0, 0.5),
    ("soude", 40, 75.0, 60.0),
    ("rincage", 20, 40.0, 0.5),
    ("acide", 30, 65.0, 40.0),
    ("desinfection", 20, 92.0, 0.5),
    ("attente", 60, 20.0, 0.5),
]

# Pannes que l'on peut déclencher, avec leur explication
PANNES_CONNUES = {
    "vanne_bloquee_V12": "V12 reste fermée alors que la consigne demande 'ouverte'",
    "cavitation_P01": "La pompe P01 cavite : vibration élevée, courant instable, débit en baisse",
    "refroidissement_PAST01": "L'eau chaude du pasteurisateur refroidit : le lait sort sous 72 °C",
    "cuve_chaude_T01": "Le groupe froid de la cuve T01 est en panne : le lait se réchauffe",
    "cip_soude_froide": "Pendant la phase soude, la température du CIP reste sous 70 °C",
    "derive_lente_P01": "Usure progressive de P01 : vibration et courant montent lentement, "
                        "sans dépasser les seuils (détectable seulement par le modèle statistique)",
    "encrassement_PAST01": "Les plaques du pasteurisateur s'encrassent : la régulation compense, "
                           "le lait reste à 72,8 °C (détectable seulement par le modèle statistique)",
    "vanne_lente_V20": "L'actionneur de la vanne V20 s'use : ses manœuvres deviennent lentes",
    "fuite_siege_V20": "Le siège de la vanne V20 fuit : du lait passe alors qu'elle est fermée",
    "vanne_bloquee_V20": "La vanne V20 se bloque et ne suit plus sa commande",
    "perte_surpression_PAST01": "En régénération, le lait pasteurisé perd sa surpression sur le lait cru",
}

MODES_LIGNE = ("production", "cip", "arret")
DUREE_DERIVE = 180          # secondes pour que la dérive lente de P01 atteigne son maximum
DUREE_ENCRASSEMENT = 1800   # l'échangeur perd 15 % de son coefficient d'échange en 30 min (accéléré)
CYCLE_V20 = 40              # V20 s'ouvre 20 s puis se ferme 20 s

# Point de fonctionnement de la ligne selon le mode
#   débit L/h, T lait entrée, consigne T sortie, T eau chaude, (vibration, courant) de P01 et P02
REGIMES = {
    "production": dict(debit=12000, T_in=50.0, consigne=72.8, T_chaud=88.0, p01=(1.5, 12.0), p02=(1.4, 11.5)),
    "cip":        dict(debit=15000, T_in=70.0, consigne=78.0, T_chaud=90.0, p01=(1.8, 13.5), p02=(1.6, 12.5)),
    "arret":      dict(debit=0, T_in=20.0, consigne=None, T_chaud=60.0, p01=(0.0, 0.0), p02=(0.0, 0.0)),
}

# --- Échangeur à plaques (section de chauffage du pasteurisateur), méthode ε-NTU ---
CP_LAIT, CP_EAU, RHO_LAIT = 3.93, 4.18, 1.03          # kJ/(kg.K), kJ/(kg.K), kg/L


def echangeur(UA, m_p, T_p_in, m_c, T_c_in):
    """Échangeur à contre-courant. Renvoie (T lait sortie, T eau chaude sortie)."""
    C_p, C_c = m_p * CP_LAIT, m_c * CP_EAU
    C_min, C_max = min(C_p, C_c), max(C_p, C_c)
    Cr, NTU = C_min / C_max, UA / C_min
    if abs(1 - Cr) < 1e-6:
        eps = NTU / (1 + NTU)
    else:
        e = math.exp(-NTU * (1 - Cr))
        eps = (1 - e) / (1 - Cr * e)
    Q = eps * C_min * (T_c_in - T_p_in)
    return T_p_in + Q / C_p, T_c_in - Q / C_c


def debit_chaud_regule(UA, m_p, T_p_in, T_c_in, consigne, m_max=15.0):
    """La régulation ajuste le débit d'eau chaude (kg/s) pour tenir la consigne de sortie du lait."""
    bas, haut = 0.2, m_max
    if echangeur(UA, m_p, T_p_in, haut, T_c_in)[0] < consigne:
        return haut                                   # consigne inatteignable : eau chaude au maximum
    for _ in range(40):
        milieu = (bas + haut) / 2
        if echangeur(UA, m_p, T_p_in, milieu, T_c_in)[0] < consigne:
            bas = milieu
        else:
            haut = milieu
    return haut


def _ua_propre():
    """Coefficient d'échange de l'échangeur propre (calé pour 4,5 kg/s d'eau chaude à 85 °C)."""
    m_p = 12000 * RHO_LAIT / 3600
    bas, haut = 1.0, 200.0
    for _ in range(60):
        ua = (bas + haut) / 2
        if echangeur(ua, m_p, 50.0, 4.5, 85.0)[0] < 72.8:
            bas = ua
        else:
            haut = ua
    return ua


UA_PROPRE = _ua_propre()


class Usine:
    def __init__(self, config, graine=None):
        # Réglages de chaque capteur, lus depuis usine.yaml
        self.reglages = {}
        # État "réel" de l'usine, sans bruit de mesure
        self.etat = {}
        for nom_equip, equip in config["equipements"].items():
            for nom_capteur, reglage in equip["capteurs"].items():
                cle = (nom_equip, nom_capteur)
                self.reglages[cle] = reglage
                self.etat[cle] = reglage["valeur"]

        self.alea = random.Random(graine)
        phases = [self.alea.uniform(0, 2 * math.pi) for _ in range(3)]
        self.phases = phases
        self.t = 0
        self.mode = "production"
        # Le CIP démarre en "attente"
        self.phase_cip = len(PHASES_CIP) - 1
        self.temps_dans_phase = 0
        self.secondes_derive = 0
        self.secondes_encrassement = 0
        self.m_chaud = 4.5                 # débit d'eau chaude (kg/s)
        self.pos_v20 = 0.0                 # position de V20 (%)
        self.alea_v20 = 1.0
        self.manoeuvre_v20 = []            # mesures de la manœuvre en cours (position, débit)

    def _approcher(self, cle, cible, vitesse):
        """La valeur se rapproche de sa cible petit à petit (comme une vraie température)."""
        actuelle = self.etat[cle]
        self.etat[cle] = actuelle + (cible - actuelle) * vitesse

    def _avancer_cip(self):
        self.temps_dans_phase += 1
        duree = PHASES_CIP[self.phase_cip][1]
        if self.temps_dans_phase >= duree:
            self.phase_cip = (self.phase_cip + 1) % len(PHASES_CIP)
            self.temps_dans_phase = 0

    def pas(self, pannes, mode=None):
        """Fait avancer la simulation d'une seconde. `pannes` = ensemble des pannes actives."""
        e = self.etat
        self.t += 1
        if mode in MODES_LIGNE and mode != self.mode:
            self.mode = mode
            e[("LIGNE", "Duree_mode")] = 0.0
        e[("LIGNE", "Mode")] = self.mode
        e[("LIGNE", "Duree_mode")] = e.get(("LIGNE", "Duree_mode"), 0.0) + 1
        r = REGIMES[self.mode]

        # Point de fonctionnement qui varie lentement (cadence, régénération, chaudière)
        variation = 1 + 0.05 * math.sin(2 * math.pi * self.t / 900 + self.phases[0])
        debit_ligne = r["debit"] * variation
        T_in_cible = r["T_in"] + 1.5 * math.sin(2 * math.pi * self.t / 1300 + self.phases[1])
        T_chaud_cible = r["T_chaud"] + 1.0 * math.sin(2 * math.pi * self.t / 700 + self.phases[2])
        if "refroidissement_PAST01" in pannes:
            T_chaud_cible = 78.0                       # la chaudière ne chauffe plus assez
        charge = debit_ligne / r["debit"] if r["debit"] else 0.0

        # --- Pompe P01 (alimente le pasteurisateur) ---
        # Dérive lente : progresse de 0 à 1 en DUREE_DERIVE secondes, puis reste au maximum
        self.secondes_derive = self.secondes_derive + 1 if "derive_lente_P01" in pannes else 0
        usure = min(self.secondes_derive / DUREE_DERIVE, 1.0)
        v1, i1 = r["p01"]
        e[("P01", "Etat")] = "marche" if v1 else "arret"
        if "cavitation_P01" in pannes and v1:
            self._approcher(("P01", "Vibration"), 6.5, 0.2)
            e[("P01", "Courant")] = 10.0 + self.alea.uniform(-1.5, 1.5)   # courant qui oscille
            debit_cible = 9000
        else:
            # Usure : vibration +0,9 mm/s et courant +1 A (sous les seuils de 2,8 mm/s et 14 A)
            self._approcher(("P01", "Vibration"), (v1 * (0.85 + 0.15 * charge) + 0.9 * usure) if v1 else 0.0, 0.2)
            self._approcher(("P01", "Courant"), (i1 * (0.7 + 0.3 * charge) + 1.0 * usure) if i1 else 0.0, 0.3)
            debit_cible = max(debit_ligne - 900 * usure, 0.0)

        # --- Pompe P02 (lait pasteurisé vers les cuves) : sa charge suit le débit réel de la ligne ---
        v2, i2 = r["p02"]
        e[("P02", "Etat")] = "marche" if v2 else "arret"
        charge2 = debit_cible / r["debit"] if r["debit"] else 0.0
        self._approcher(("P02", "Vibration"), v2 * (0.85 + 0.15 * charge2) if v2 else 0.0, 0.2)
        self._approcher(("P02", "Courant"), i2 * (0.7 + 0.3 * charge2) if i2 else 0.0, 0.3)
        self._approcher(("P02", "Debit"), debit_cible, 0.2)

        # --- Pasteurisateur PAST01 : échangeur à plaques régulé ---
        self._approcher(("PAST01", "Debit"), debit_cible, 0.2)
        self._approcher(("PAST01", "T_lait_entree"), T_in_cible, 0.05)
        self._approcher(("PAST01", "T_eau_chaude_entree"), T_chaud_cible, 0.05)
        self.secondes_encrassement = self.secondes_encrassement + 1 if "encrassement_PAST01" in pannes else 0
        f = min(self.secondes_encrassement / DUREE_ENCRASSEMENT, 1.0)
        UA = 1 / (1 / UA_PROPRE + f * (1 / 0.85 - 1) / UA_PROPRE)
        m_lait = e[("PAST01", "Debit")] * RHO_LAIT / 3600
        T_in, T_chaud = e[("PAST01", "T_lait_entree")], e[("PAST01", "T_eau_chaude_entree")]
        if r["consigne"] is not None and m_lait > 0.1:
            cible_m = debit_chaud_regule(UA, m_lait, T_in, T_chaud, r["consigne"])
            self.m_chaud += (cible_m - self.m_chaud) * 0.15
            T_out, T_c_out = echangeur(UA, m_lait, T_in, self.m_chaud, T_chaud)
        else:
            self.m_chaud += (0.5 - self.m_chaud) * 0.15
            T_out, T_c_out = 20.0, T_chaud - 2
        self._approcher(("PAST01", "TT_sortie"), T_out, 0.3)
        self._approcher(("PAST01", "T_eau_chaude_sortie"), T_c_out, 0.3)
        e[("PAST01", "Debit_eau_chaude")] = self.m_chaud * 3600
        e[("PAST01", "dP_lait")] = 60 * (e[("PAST01", "Debit")] / 12000) ** 2 * (1 + 0.4 * f)
        e[("PAST01", "dP_eau_chaude")] = 40 * (self.m_chaud / 4.5) ** 2
        # Règle de sécurité réelle : sous 72 °C, la vanne FDV renvoie le lait en arrière
        e[("PAST01", "FDV_position")] = "forward" if e[("PAST01", "TT_sortie")] >= 72.0 else "divert"
        # Régénération : le lait pasteurisé doit rester à plus haute pression que le lait cru
        self._approcher(("PAST01", "dP_regeneration"), 3.0 if "perte_surpression_PAST01" in pannes else 50.0, 0.02)

        # --- Vannes tout-ou-rien : la position suit la consigne, sauf si la vanne est bloquée ---
        for vanne in ("V10", "V11", "V12"):
            e[(vanne, "Position")] = e[(vanne, "Consigne")]
        if "vanne_bloquee_V12" in pannes:
            e[("V12", "Position")] = "fermee"

        # --- Vanne V20 (routage vers T02) : manœuvre régulière, position en % ---
        commande = 100.0 if (self.mode != "arret" and (self.t % CYCLE_V20) < CYCLE_V20 // 2) else 0.0
        if commande != e[("V20", "Commande")]:
            self._bilan_manoeuvre_v20(e[("V20", "Commande")])
            self.alea_v20 = self.alea.gauss(1.0, 0.08)          # chaque manœuvre est un peu différente
        e[("V20", "Commande")] = commande
        vitesse = (8.0 if "vanne_lente_V20" in pannes else 40.0) * self.alea_v20   # % de course par seconde
        if "vanne_bloquee_V20" not in pannes:
            self.pos_v20 += max(-vitesse, min(vitesse, commande - self.pos_v20))
        e[("V20", "Position")] = self.pos_v20
        fuite = 0.03 * 6000 if ("fuite_siege_V20" in pannes and self.pos_v20 < 1) else 0.0
        e[("V20", "Debit")] = (6000 * self.pos_v20 / 100 if self.mode != "arret" else 0.0) + fuite
        self.manoeuvre_v20.append((self.pos_v20 + self.alea.gauss(0, 0.5),
                                   max(e[("V20", "Debit")] + self.alea.gauss(0, 40), 0.0)))

        # --- Cuves ---
        temp_t01 = 12.0 if "cuve_chaude_T01" in pannes else 4.0
        self._approcher(("T01", "Temperature"), temp_t01, 0.01)   # lent : une cuve a beaucoup d'inertie
        self._approcher(("T02", "Temperature"), 4.5, 0.01)

        # --- CIP + pompe P03 ---
        self._avancer_cip()
        nom_phase, _, temp_cip, cond_cip = PHASES_CIP[self.phase_cip]
        if nom_phase == "soude" and "cip_soude_froide" in pannes:
            temp_cip = 62.0
        e[("CIP01", "Phase")] = nom_phase
        self._approcher(("CIP01", "Temperature"), temp_cip, 0.15)
        self._approcher(("CIP01", "Conductivite"), cond_cip, 0.3)

        if nom_phase == "attente":
            e[("P03", "Etat")] = "arret"
            self._approcher(("P03", "Vibration"), 0.0, 0.5)
            self._approcher(("P03", "Courant"), 0.0, 0.5)
        else:
            e[("P03", "Etat")] = "marche"
            self._approcher(("P03", "Vibration"), 1.6, 0.3)
            self._approcher(("P03", "Courant"), 9.0, 0.3)

    def _bilan_manoeuvre_v20(self, ancienne_commande):
        """
        Comme une tête de commande de vanne intelligente : à la fin de chaque demi-cycle,
        elle publie le temps de manœuvre (passage à 90 % ou 10 % de course, interpolé)
        et le débit moyen une fois la vanne stabilisée (ouverte, ou fermée = fuite de siège).
        """
        mesures, self.manoeuvre_v20 = self.manoeuvre_v20, []
        if len(mesures) < CYCLE_V20 // 2:
            return
        positions = [p for p, _ in mesures]
        stabilise = sum(d for _, d in mesures[10:]) / len(mesures[10:])
        ouverture = ancienne_commande > 50
        seuil = 90 if ouverture else 10
        temps = 20.0                                   # jamais atteint : vanne bloquée
        for i, p in enumerate(positions):
            if (p >= seuil) if ouverture else (p <= seuil):
                if i == 0:
                    temps = 0.0
                else:
                    temps = i - 1 + (seuil - positions[i - 1]) / (p - positions[i - 1])
                break
        if ouverture:
            self.etat[("V20", "Temps_ouverture")], self.etat[("V20", "Debit_ouvert")] = temps, stabilise
        else:
            self.etat[("V20", "Temps_fermeture")], self.etat[("V20", "Debit_ferme")] = temps, stabilise

    def mesures(self):
        """Ce que les capteurs affichent : l'état réel + un petit bruit de mesure."""
        resultat = {}
        for cle, valeur in self.etat.items():
            if isinstance(valeur, (int, float)):
                bruit = self.reglages[cle].get("bruit", 0)
                mesure = valeur + self.alea.gauss(0, bruit) if valeur != 0 else 0.0
                resultat[cle] = round(float(max(mesure, 0.0)), 2)
            else:
                resultat[cle] = valeur
        return resultat
