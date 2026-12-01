# Fiches équipements de la laiterie

## PAST01 : pasteurisateur HTST
Chauffe le lait à au moins 72 °C pendant 15 s dans un chambreur, puis le refroidit. Débit nominal environ 12 000 L/h. La vanne FDV dérive le lait si la température est insuffisante. Le chauffage se fait dans un échangeur à plaques alimenté en eau chaude régulée ; dans la section de régénération, le lait pasteurisé doit rester à plus haute pression que le lait cru (au moins 6,9 kPa).

## P01 : pompe lait cru
Aspire le lait cru de la cuve T01 et alimente le pasteurisateur. Courant normal environ 12 A, vibration normale environ 1,5 mm/s.

## P02 : pompe lait pasteurisé
Envoie le lait pasteurisé vers la cuve T02 et le conditionnement. Courant normal environ 11,5 A.

## P03 : pompe CIP
Fait circuler les solutions de nettoyage. Elle ne tourne que pendant un cycle CIP.

## V10 : vanne d'entrée du pasteurisateur
Vanne pneumatique. Ouverte, elle laisse passer le lait cru vers le pasteurisateur.

## V11 : vanne de sortie de la cuve T01
Vanne pneumatique. Elle isole ou vide la cuve de lait cru.

## V12 : vanne vers le conditionnement
Vanne pneumatique. Ouverte, elle envoie le lait pasteurisé vers la ligne de conditionnement.

## V20 : vanne de routage vers la cuve T02
Vanne pneumatique à manœuvres régulières (ouverture puis fermeture toutes les 20 s). Sa tête de commande mesure à chaque manœuvre le temps d'ouverture, le temps de fermeture et le débit vanne ouverte et fermée.

## LIGNE : mode de fonctionnement
La ligne est en production, en nettoyage CIP ou à l'arrêt. Le modèle statistique a une référence par mode ; pendant les 2 minutes qui suivent un changement de mode, il ne rend pas de verdict.

## T01 : cuve de lait cru
Stockage du lait cru à 4 °C (maximum 6 °C), avec agitateur.

## T02 : cuve de lait pasteurisé
Stockage du lait pasteurisé à 4 °C (maximum 6 °C), avec agitateur.

## CIP01 : station de nettoyage en place
Prépare et fait circuler l'eau, la soude et l'acide pour nettoyer les circuits.
