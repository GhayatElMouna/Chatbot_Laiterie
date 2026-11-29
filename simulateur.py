"""
Simulateur physique de la laiterie virtuelle.

Ce fichier ne connaît rien à OPC UA : il calcule seulement, seconde après
seconde, l'état "réel" de l'usine (températures, vibrations, vannes...)
en fonction des pannes actives. Le serveur OPC UA se contente ensuite
d'afficher ces valeurs.
"""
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
    "refroidissement_PAST01": "La température de sortie du pasteurisateur descend sous 72 °C",
    "cuve_chaude_T01": "Le groupe froid de la cuve T01 est en panne : le lait se réchauffe",
    "cip_soude_froide": "Pendant la phase soude, la température du CIP reste sous 70 °C",
    "derive_lente_P01": "Usure progressive de P01 : vibration et courant montent lentement, "
                        "sans dépasser les seuils (détectable seulement par le modèle statistique)",
}

DUREE_DERIVE = 180   # secondes pour que la dérive lente atteigne son maximum


class Usine:
    def __init__(self, config):
        # Réglages de chaque capteur, lus depuis usine.yaml
        self.reglages = {}
        # État "réel" de l'usine, sans bruit de mesure
        self.etat = {}
        for nom_equip, equip in config["equipements"].items():
            for nom_capteur, reglage in equip["capteurs"].items():
                cle = (nom_equip, nom_capteur)
                self.reglages[cle] = reglage
                self.etat[cle] = reglage["valeur"]

        # Le CIP démarre en "attente"
        self.phase_cip = len(PHASES_CIP) - 1
        self.temps_dans_phase = 0
        self.secondes_derive = 0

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

    def pas(self, pannes):
        """Fait avancer la simulation d'une seconde. `pannes` = ensemble des pannes actives."""
        e = self.etat

        # --- Pompe P01 (alimente le pasteurisateur) ---
        # Dérive lente : progresse de 0 à 1 en DUREE_DERIVE secondes, puis reste au maximum
        self.secondes_derive = self.secondes_derive + 1 if "derive_lente_P01" in pannes else 0
        usure = min(self.secondes_derive / DUREE_DERIVE, 1.0)

        if "cavitation_P01" in pannes:
            self._approcher(("P01", "Vibration"), 6.5, 0.2)
            e[("P01", "Courant")] = 10.0 + random.uniform(-1.5, 1.5)   # courant qui oscille
            debit_cible = 9000
        else:
            # Usure : vibration 1,5 -> 2,4 mm/s et courant 12 -> 13 A (sous les seuils de 2,8 et 14)
            self._approcher(("P01", "Vibration"), 1.5 + 0.9 * usure, 0.2)
            self._approcher(("P01", "Courant"), 12.0 + 1.0 * usure, 0.3)
            debit_cible = 12000 - 900 * usure                          # reste au-dessus de 10 000

        # --- Pasteurisateur PAST01 ---
        temp_cible = 70.5 if "refroidissement_PAST01" in pannes else 72.8
        self._approcher(("PAST01", "TT_sortie"), temp_cible, 0.1)
        self._approcher(("PAST01", "Debit"), debit_cible, 0.2)
        # Règle de sécurité réelle : sous 72 °C, la vanne FDV renvoie le lait en arrière
        e[("PAST01", "FDV_position")] = "forward" if e[("PAST01", "TT_sortie")] >= 72.0 else "divert"

        # --- Vannes : la position suit la consigne, sauf si la vanne est bloquée ---
        for vanne in ("V10", "V11", "V12"):
            e[(vanne, "Position")] = e[(vanne, "Consigne")]
        if "vanne_bloquee_V12" in pannes:
            e[("V12", "Position")] = "fermee"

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

    def mesures(self):
        """Ce que les capteurs affichent : l'état réel + un petit bruit de mesure."""
        resultat = {}
        for cle, valeur in self.etat.items():
            if isinstance(valeur, (int, float)):
                bruit = self.reglages[cle].get("bruit", 0)
                mesure = valeur + random.gauss(0, bruit) if valeur != 0 else 0.0
                resultat[cle] = round(float(max(mesure, 0.0)), 2)
            else:
                resultat[cle] = valeur
        return resultat
