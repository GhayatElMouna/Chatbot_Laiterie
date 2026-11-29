# Fiche de dépannage : usure progressive détectée par le modèle statistique

Équipements concernés : P01 (pompe lait cru) et, à terme, les autres pompes.

## Symptôme
Le modèle statistique lève une ALERTE « comportement inhabituel » sur la pompe : la vibration,
le courant et le débit s'écartent ensemble de leur fonctionnement normal appris, alors qu'aucun
seuil de sécurité n'est dépassé (vibration encore sous 2,8 mm/s, courant sous 14 A).

## Ce que cela signifie
C'est un signal précoce de maintenance prédictive : la pompe commence à se dégrader.
Les causes les plus fréquentes sont l'usure des roulements, un défaut de lubrification,
un désalignement entre le moteur et la pompe, ou l'usure de la roue.
Il n'y a pas de danger immédiat, mais la tendance doit être suivie.

## Actions à mener
1. Confirmer la tendance dans Grafana ou avec la question « depuis quand la pompe vibre ? ».
2. Écouter la pompe et contrôler la température des paliers au toucher ou au thermomètre infrarouge.
3. Vérifier la lubrification des roulements selon le plan de graissage.
4. Contrôler l'alignement moteur-pompe et le serrage des fixations du socle lors du prochain arrêt.
5. Planifier une inspection de maintenance avant que la vibration atteigne 2,8 mm/s (zone C).
6. Noter l'alerte, les valeurs mesurées et les actions dans le cahier de maintenance.

## À ne pas faire
Ne pas arrêter la production en urgence pour cette seule alerte : l'arrêt se planifie.
