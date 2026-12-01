# Fiche de dépannage : vanne qui ne confirme pas sa position

Équipements concernés : V10, V11, V12 et V20 (vannes pneumatiques à simple effet, retour par ressort).
Pour V20, le blocage est détecté quand une manœuvre n'atteint pas sa position en 20 s.

## Symptôme
La position réelle de la vanne est différente de la consigne envoyée par l'automate.
Exemple : consigne « ouverte », position réelle « fermée ». Le moteur de règles lève une ANOMALIE.

## Conséquences
- V10 bloquée fermée : le pasteurisateur n'est plus alimenté.
- V11 bloquée : la cuve T01 ne peut pas être vidée ou isolée.
- V12 bloquée fermée : le lait pasteurisé ne part pas vers le conditionnement, la cuve T02 se remplit.

## Causes probables (de la plus fréquente à la plus rare)
1. Pression d'air comprimé insuffisante (normale : 6 bar).
2. Électrovanne de pilotage défectueuse ou non alimentée.
3. Capteur de fin de course déréglé ou encrassé (la vanne a bougé mais le retour est faux).
4. Actionneur ou joint de vanne grippé.

## Actions à mener
1. Vérifier sur le manomètre de la vanne que la pression d'air est d'au moins 6 bar.
2. Vérifier que le voyant de l'électrovanne de pilotage s'allume quand la consigne change.
3. Observer la tige de l'actionneur : si elle a bougé, contrôler et régler le capteur de fin de course.
4. Si la tige ne bouge pas avec une pression correcte, appliquer la procédure de consignation, puis faire intervenir la maintenance pour l'actionneur.
5. Consigner l'événement dans le cahier de quart.

## Interdit
Ne jamais forcer manuellement une vanne en production sans consignation préalable.
