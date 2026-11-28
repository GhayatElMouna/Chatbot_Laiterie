"""
Moteur de règles de la laiterie.

Il reçoit les mesures de l'usine et décide, pour chaque équipement :
    OK       -> tout est normal
    ALERTE   -> à surveiller (valeur hors plage normale, dérive)
    ANOMALIE -> problème réel à traiter (sécurité, qualité, panne)

Chaque alarme contient un message en français clair : c'est ce texte que
le chatbot utilisera pour répondre. Le chatbot n'invente donc jamais un
diagnostic : il s'appuie sur ces règles.
"""

NIVEAUX = {"OK": 0, "ALERTE": 1, "ANOMALIE": 2}

# Seuils de référence
TEMP_PASTEURISATION_MIN = 72.0     # °C, pasteurisation HTST (72 °C / 15 s)
VIBRATION_ZONE_C = 2.8             # mm/s, ISO 10816-3 : à surveiller
VIBRATION_ZONE_D = 4.5             # mm/s, ISO 10816-3 : risque de dommage
TEMP_CUVE_MAX = 6.0                # °C, lait cru stocké à l'usine
TEMP_SOUDE_MIN = 70.0              # °C, phase soude du CIP
DELAI_CHAUFFE_SOUDE = 15           # s, temps laissé au CIP pour atteindre sa température

# Capteurs déjà traités par une règle spécifique (pas de règle "plage normale" en double)
CAPTEURS_SPECIFIQUES = {"TT_sortie", "Vibration", "Temperature"}


def _alarme(equipement, niveau, message):
    return {"equipement": equipement, "niveau": niveau, "message": message}


def evaluer(config, mesures, secondes_dans_phase_cip=0):
    """
    config  : contenu de usine.yaml
    mesures : {(equipement, capteur): valeur}
    Renvoie la liste des alarmes actives.
    """
    alarmes = []
    m = mesures

    # --- Règle 1 : vannes (position réelle = position demandée) ---
    for equip in config["equipements"]:
        if (equip, "Consigne") in m and (equip, "Position") in m:
            consigne, position = m[(equip, "Consigne")], m[(equip, "Position")]
            if consigne != position:
                alarmes.append(_alarme(
                    equip, "ANOMALIE",
                    f"La vanne {equip} ne confirme pas sa position : consigne '{consigne}', "
                    f"position réelle '{position}'. Vérifier l'actionneur, l'air comprimé "
                    f"et le capteur de position."))

    # --- Règle 2 : pasteurisateur ---
    temp = m.get(("PAST01", "TT_sortie"))
    if temp is not None and temp < TEMP_PASTEURISATION_MIN:
        alarmes.append(_alarme(
            "PAST01", "ANOMALIE",
            f"Température de sortie {temp} °C, sous le minimum de pasteurisation "
            f"({TEMP_PASTEURISATION_MIN} °C). Le lait n'est pas pasteurisé correctement."))
    if m.get(("PAST01", "FDV_position")) == "divert":
        alarmes.append(_alarme(
            "PAST01", "ANOMALIE",
            "La vanne de dérivation (FDV) est en position 'divert' : le lait est renvoyé "
            "en amont au lieu de partir vers les cuves."))

    # --- Règle 3 : vibration des pompes en marche (ISO 10816-3) ---
    for equip in config["equipements"]:
        vib = m.get((equip, "Vibration"))
        if vib is None or m.get((equip, "Etat")) != "marche":
            continue
        if vib > VIBRATION_ZONE_D:
            alarmes.append(_alarme(
                equip, "ANOMALIE",
                f"Vibration {vib} mm/s, au-dessus de {VIBRATION_ZONE_D} mm/s (zone D ISO 10816-3). "
                f"Risque de dommage : vérifier une cavitation, l'alignement et les roulements."))
        elif vib > VIBRATION_ZONE_C:
            alarmes.append(_alarme(
                equip, "ALERTE",
                f"Vibration {vib} mm/s, au-dessus de {VIBRATION_ZONE_C} mm/s (zone C ISO 10816-3). "
                f"À surveiller."))

    # --- Règle 4 : température des cuves ---
    for equip in ("T01", "T02"):
        t = m.get((equip, "Temperature"))
        if t is not None and t > TEMP_CUVE_MAX:
            alarmes.append(_alarme(
                equip, "ALERTE",
                f"Température du lait {t} °C, au-dessus de {TEMP_CUVE_MAX} °C. "
                f"Vérifier le groupe froid et l'agitateur."))

    # --- Règle 5 : CIP, phase soude trop froide ---
    if (m.get(("CIP01", "Phase")) == "soude"
            and secondes_dans_phase_cip > DELAI_CHAUFFE_SOUDE
            and m.get(("CIP01", "Temperature"), 99) < TEMP_SOUDE_MIN):
        alarmes.append(_alarme(
            "CIP01", "ANOMALIE",
            f"Phase soude à {m[('CIP01', 'Temperature')]} °C, sous {TEMP_SOUDE_MIN} °C : "
            f"le nettoyage n'est pas efficace. Vérifier le chauffage du CIP."))

    # --- Règle 6 : toute autre valeur hors de sa plage normale (usine.yaml) ---
    for equip, infos in config["equipements"].items():
        for capteur, reglage in infos["capteurs"].items():
            if capteur in CAPTEURS_SPECIFIQUES or "min" not in reglage:
                continue
            v = m.get((equip, capteur))
            if v is None:
                continue
            if not (reglage["min"] <= v <= reglage["max"]):
                alarmes.append(_alarme(
                    equip, "ALERTE",
                    f"{capteur} = {v} {reglage.get('unite', '')}, hors de la plage normale "
                    f"({reglage['min']} – {reglage['max']} {reglage.get('unite', '')})."))

    return alarmes


def statut_equipement(equipement, alarmes):
    """Le statut d'un équipement = le niveau de sa pire alarme."""
    niveau = "OK"
    for a in alarmes:
        if a["equipement"] == equipement and NIVEAUX[a["niveau"]] > NIVEAUX[niveau]:
            niveau = a["niveau"]
    return niveau
