# Fiche de dépannage : encrassement de l'échangeur à plaques du pasteurisateur

Équipement concerné : PAST01 (pasteurisateur HTST, section de chauffage à plaques).

## Symptôme
Le modèle statistique lève une ALERTE « comportement inhabituel de PAST01 » : le résidu thermique
augmente (l'eau chaude ressort plus chaude que prévu) et/ou la perte de charge côté lait augmente.
Le lait reste pourtant à 72,8 °C : la régulation compense en envoyant plus d'eau chaude.
Aucune règle de sécurité n'est déclenchée.

## Ce que cela signifie
Les plaques de l'échangeur s'encrassent : des dépôts de protéines et de minéraux (« pierre de lait »)
réduisent l'échange de chaleur et freinent le passage du lait. C'est un signal précoce : si
l'encrassement continue, la régulation finira par ne plus pouvoir compenser et le lait passera
sous 72 °C (dérivation par la vanne FDV, arrêt de production).

## Actions à mener
1. Confirmer la tendance : comparer le débit d'eau chaude, la température de sortie de l'eau chaude
   et la perte de charge côté lait avec les valeurs habituelles.
2. Vérifier que le dernier nettoyage CIP a été conforme (températures, concentrations, durées des
   phases soude et acide) : un CIP insuffisant est la cause la plus fréquente.
3. Planifier un nettoyage CIP anticipé de la ligne au prochain créneau possible.
4. Si l'alerte persiste après un CIP conforme, programmer une inspection des plaques et des joints
   au prochain arrêt.
5. Contrôler le circuit d'eau chaude (filtre, vanne de régulation) pour écarter une cause côté eau.
6. Noter l'alerte, les valeurs mesurées et les actions dans le cahier de maintenance.

## À ne pas faire
Ne pas augmenter manuellement la température de l'eau chaude pour compenser : cela accélère
l'encrassement. Ne pas arrêter la production en urgence pour cette seule alerte : le nettoyage se planifie.
