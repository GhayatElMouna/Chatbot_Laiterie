# Fiche de dépannage : température de pasteurisation insuffisante

Équipement concerné : PAST01 (pasteurisateur HTST).

## Rappel de la règle
Le lait doit être maintenu à au moins 72 °C pendant au moins 15 secondes dans le chambreur.
C'est un point critique (CCP) du plan HACCP.

## Symptôme
- Température de sortie du chambreur (TT_sortie) inférieure à 72,0 °C.
- La vanne de dérivation FDV passe automatiquement en position « divert ».
- Le moteur de règles lève deux ANOMALIES sur PAST01.

## Que fait la vanne FDV
En position « divert », la vanne renvoie le lait insuffisamment chauffé vers le bac de lancement, au lieu de l'envoyer vers les cuves de lait pasteurisé. C'est une sécurité automatique : elle empêche du lait non conforme d'avancer.

## Causes probables
1. Manque de fluide chauffant (eau chaude ou vapeur) : vanne de régulation, chaudière.
2. Encrassement de l'échangeur à plaques (la chaleur passe moins bien).
3. Débit de lait trop élevé par rapport à la capacité de chauffe.
4. Dérive de la sonde de température.

## Actions à mener
1. Ne pas forcer la vanne FDV en position « forward ».
2. Vérifier la température et la pression du fluide chauffant.
3. Comparer la sonde de sortie avec le thermomètre de référence.
4. Si l'échangeur est encrassé, programmer un cycle CIP.
5. Le lait dérivé doit être retraité : voir la consigne HACCP « lait dérivé ».
6. Enregistrer l'écart, l'heure et les actions dans le registre HACCP.
