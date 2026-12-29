# Scanner rétro

Appli Android qui identifie un jeu, une console ou un accessoire à partir d'une photo. Tout le calcul se fait dans le téléphone, sans compte ni abonnement.

- **Télécharger l'APK :** page [Releases](../../releases).
- **Jaquettes :** 7 271 boîtes européennes, 13 consoles (empreintes dans `www/vecs.bin`, fiches dans `www/games.json`).
- **Matériel :** consoles et accessoires de `outils/catalogue.txt`. Ajouter une ligne puis pousser suffit : GitHub Actions refabrique la base et l'APK.
- **Mesures et captures :** branche `resultats`.

## Signature

Mettre la clé de signature, encodée en base64, dans le secret `CLE_JKS_B64` du dépôt. Sans lui, chaque APK porte une clé provisoire et ne peut pas remplacer le précédent. Ne jamais ajouter la clé au dépôt.

## Sources

Fiches et jaquettes : libretro-database et libretro-thumbnails. Photos de référence du matériel : Wikimedia Commons, auteur et licence affichés dans la fiche ; elles sont lues en ligne et ne sont pas incluses dans l'APK. Modèles : MobileNetV2 (d-li14, Apache 2.0) et CLIP ou SigLIP selon les mesures. Exécution : ONNX Runtime Web (MIT).
