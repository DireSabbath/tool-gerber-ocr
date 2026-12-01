> [English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Español](README.es.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [日本語](README.ja.md) | [Português](README.pt.md) | [한국어](README.ko.md) | [العربية](README.ar.md) | [Русский](README.ru.md) | [Italiano](README.it.md)

# Export OCR des désignations de sérigraphie Gerber

Fenêtre d'application autonome (pas un navigateur) : après l'import d'un Gerber RS-274X, vérifier d'abord l'orientation de la carte et cocher les couches, puis sélectionner au rectangle les pastilles identiques pour extraire les coordonnées, supprimer les panneaux superflus et n'en garder qu'un, ouvrir « Correction OCR en direct des désignations » pour reconnaître les désignations de sérigraphie, et enfin exporter. Barre de couches à gauche, barre de coordonnées à droite ; la largeur des deux colonnes s'ajuste au contenu au chargement, et le canevas d'aperçu zoome et se déplace comme Yuhua GerView.

1. **Fichier → Ouvrir un fichier** (RS-274X / `.gbx`, y compris `to`/`ts` sans extension), confirmer la face dessus/dessous et cocher les couches voulues
2. Sur la couche pastilles/pâte de brasure, **sélectionner au rectangle les pastilles identiques** pour extraire les coordonnées ; après avoir encadré une zone, utiliser le menu contextuel **Ne garder que le panneau sélectionné** pour retirer les autres panneaux
3. **Fichier → OCR des désignations** ouvre « Correction OCR en direct des désignations » : cocher **Étiquetage automatique** pour scanner la sérigraphie (C63, U11…) et la coller sur les composants ; décoché, seuls les graphiques sont affichés et vous saisissez la désignation après un clic. F1/F2 précédent/suivant
4. **Fichier → Exporter** CSV, Excel, PDF du plan de désignations

Les cartes d'exemple (`111/`, `DS2L02196A/`, `灯板.gbx`) ne sont pas dans l'arbre Git ; voir `business-gerber-data.zip` dans « Ressources de référence / gros fichiers » plus bas. Après l'avoir décompressé à la racine du dépôt, la fenêtre charge `DS2L02196A` automatiquement au démarrage.

## Périmètre

Quatre étapes seulement : importer un Gerber RS-274X et confirmer l'orientation/les couches → sélectionner les pastilles, extraire les coordonnées et ne garder qu'un panneau → correction OCR en direct des désignations (l'étiquetage automatique est activable) → exporter CSV / Excel / PDF du plan de désignations.

N'inclut pas la programmation SMT, le MES, les bibliothèques de composants, les feeders, l'apprentissage machine, les opérations de couches Yamaha/ODB/DXF/perçage/liste de connexions/CAM, ni d'interface web.

## Installation

```bash
sudo apt-get install -y tesseract-ocr
pip install -r requirements.txt
```

## Fenêtre d'application autonome

```bash
python -m gerber_ocr
# 或
python -m gerber_ocr serve --samples .
```

Le titre de la fenêtre est `Gerber 位号识别` : canevas Gerber noir, pastilles magenta, sérigraphie blanche, réticule blanc sur toute la fenêtre (point rouge à l'intersection), HUD en haut à gauche (coordonnées/zoom/**positif négatif**/**couche de coordonnées**). La barre de menus supérieure est **Fichier / Affichage / Couche / Édition / OCR des désignations**. Le menu Fichier contient Ouvrir un fichier / Vider les couches / OCR des désignations / Exporter / Vers le presse-papiers. **Ouvrir un fichier** affiche « Import de fichier » (Gerber RS-274X, plusieurs couches possibles) ; après l'import, seules les couches sont chargées, aucune coordonnée n'est extraite et l'OCR ne se lance pas automatiquement. Vérifiez d'abord la face dessus/dessous dans l'affichage, puis cochez à gauche la couche pastilles ou pâte de brasure ; un clic droit sur une couche permet **positif/négatif d'une couche, rotation, miroir, micro-déplacement**. Après avoir sélectionné au rectangle des pastilles identiques, clic droit **Extraire les coordonnées des pastilles sélectionnées**, ou menu Édition **Sélectionner les pastilles identiques** / **Carte LED ronde** / **Extraire les coordonnées des pastilles identiques à 45° 1/2** / **Pivoter la couche de 90°** / **Appliquer les coordonnées du centre de pastille aux composants identiques**. **Sélectionner les pastilles identiques** étend la surbrillance par taille (L/H) et ne traite pas tout le rectangle comme un seul boîtier, ce qui perdrait la plupart des pastilles ; **Carte LED ronde** extrait en un clic les LED de tous les angles comme le fait Yuhua (angle diagonal 2) ; le menu Couche et le clic droit permettent **Pivoter de 90°**. Une fois les coordonnées présentes, le clic droit permet **Supprimer les composants sélectionnés**, **Ne garder que le panneau sélectionné**, **Rogner les couches**, **Fusionner les panneaux en une carte**. L'origine est le coin inférieur gauche de l'AABB des pastilles sélectionnées. **Fichier → OCR des désignations** ouvre « Correction OCR en direct des désignations » : l'étiquetage automatique est coché par défaut, RapidOCR scanne la sérigraphie et la colle sur les composants ; décoché, seuls les graphiques sont affichés et, après un clic sur un composant, vous saisissez dans le champ « Désignation ». F1/F2 passent au précédent/suivant. Les résultats sont écrits dans la barre de coordonnées à droite de la fenêtre (Désignation / X(mm) / Y(mm) / Rotation / Couche), la barre de couches étant à gauche ; la largeur des deux colonnes est mesurée à l'initialisation d'après les en-têtes et le contenu des cellules, et les barres latérales gauche et droite s'étendent jusqu'à ce que le texte soit entièrement visible (les colonnes restent redimensionnables ensuite). La barre inférieure répartit coordonnées relatives / zoom / nom de couche / état selon la largeur de la fenêtre, raccourcit le texte trop long et affiche le texte complet en infobulle, de sorte qu'ils ne se chevauchent jamais. **Vider les couches** décharge le Gerber, les coordonnées et l'aperçu, et le canevas redevient vide (l'image de fond importée ne reste pas). Le zoom et le déplacement du canevas suivent Yuhua GerView pcbImagePanel : la molette transforme immédiatement la dernière image vectorielle 1:1, le glisser avec le bouton droit déplace cette image, l'intersection du réticule est un point rouge ; les cadres de composants sont toujours superposés en coordonnées monde ; le redessin vectoriel avec anticrénelage se fait au repos. L'export demande d'abord la face (dessus T / dessous B) et écrit CSV / Excel / PDF du plan de désignations.

Ce programme n'a que la fenêtre de bureau, sans mode par lots en ligne de commande pour l'utilisateur. `python -m gerber_ocr` ouvre simplement la fenêtre.

## Conventions de nommage des couches

| Rôle | Indices de reconnaissance |
|------|----------|
| Sérigraphie | `SY`, `silk`, `gto`, `to`, `.gts` traits de masque de brasure (en l'absence d'overlay) |
| Coordonnées de pâte de brasure | `SolderPaste`, `钢网`, `paste`, `gtp` |
| Pastilles/cuivre | `TP`, `.gtl` / `.gbl` |

## Tests

```bash
python -m pytest tests -q
```

Sans les Gerber métier téléchargés, les cas dépendant de `111/`, `DS2L02196A/`, `灯板.gbx` sont **ignorés** (la CI ne passe pas au rouge) et la raison de l'ignorance contient la commande de téléchargement. Pour exécuter localement les tests complets au niveau carte :

```bash
gh release download refs-media --pattern 'yuhua-smt-install.zip' --dir .
gh release download refs-media --pattern 'business-gerber-data.zip' --dir .
unzip -o business-gerber-data.zip
python -m pytest tests -q
```

## Comment enregistrer une démonstration

1. Après avoir installé les dépendances, lancer la fenêtre de bureau à la racine du dépôt :
   ```bash
   python -m gerber_ocr serve --samples .
   ```
   Si les exemples sont déjà décompressés, `DS2L02196A` est chargé automatiquement (si ce dossier est absent, cliquer sur « Ouvrir » et choisir un Gerber).
2. Lancer l'enregistrement d'écran (Windows : Win+G ou OBS ; macOS : Cmd+Shift+5 ; Linux : OBS / `ffmpeg -f x11grab`). Enregistrer seulement la fenêtre du programme suffit.
3. Suivre cet ordre :
   - Déplacer la souris sur le canevas noir pour montrer le réticule sur toute la fenêtre ainsi que les coordonnées et le zoom en direct en haut à gauche ; la molette agrandit immédiatement la dernière image vectorielle (pas un PNG en escalier).
   - Après l'import du Gerber, confirmer l'orientation de la carte, cocher la couche pastilles, sélectionner les pastilles au rectangle pour extraire les coordonnées ; au besoin, ne garder que le panneau sélectionné.
   - Ouvrir **Fichier → OCR des désignations**, cocher l'étiquetage automatique, et les désignations telles que C63 et U11 apparaissent dans la barre de coordonnées à droite.
   - Cliquer sur **Fichier → Exporter**, choisir la face `T`, confirmer et choisir un dossier vide pour générer CSV / Excel / PDF du plan de désignations.
   - (Facultatif) Cliquer sur **Affichage → Négatif** / **Positif** pour changer la polarité, puis **Fichier → Ouvrir un fichier** pour charger un autre jeu d'exemples.
4. Arrêter l'enregistrement. Environ 45–90 secondes suffisent pour rendre le flux clair.

## Ressources de référence / gros fichiers

Les éléments suivants ont été retirés de l'arbre Git et déplacés vers la prépublication privée [refs-media](https://github.com/DireSabbath/gerber-ocr-export/releases/tag/refs-media) (**ne pas** écraser l'étiquette existante `windows-portable`). L'ancien `yuhua-ref` a été fusionné dans cette release sous `yuhua-smt-install.zip`. Les tests et la CI **n'ont pas besoin** de ces fichiers ; leur absence n'est pas une panne du produit.

| Chemin d'origine | Ressource de la release | Description |
|--------|----------------|------|
| `SMT生产管理系统/` | `smt-mes.zip` | Programme d'installation MES de référence (environ 41MB d'exe + désinstalleur). **Uniquement pour comparaison sur site, ce n'est pas un produit.** Ne pas inclure d'installateurs craqués/tiers dans le paquet portable ni dans d'autres releases du produit. |
| Ancien `yuhua-ref` | `yuhua-smt-install.zip` | Programme d'installation Yuhua SMT fast programming system / GerView (référence de mise en page et de chaîne Gerber). **Ce n'est pas un produit, ne pas l'inclure dans le paquet portable.** Contient la configuration SQL ; ne pas committer l'ini dans Git. |
| Interface extraite de l'installateur | `yuhua-ui.zip` | Fenêtre GerView, règles, icônes de barre d'outils, couleurs de la couche de coordonnées. **Ce n'est pas un produit, ne pas l'inclure dans le paquet portable.** Ne contient pas l'ini SQL. À utiliser pour caler le style ; inutile de décompresser tout l'installateur. |
| `demo.mp4` | `demo.mp4` | Enregistrement de démonstration (environ 12.5MB) |
| `video/` (28 `.mp4`, auparavant Git LFS) | `video.zip` | Collection de vidéos de démonstration de référence (environ 550MB) |
| `111/`, `DS2L02196A/`, `灯板.gbx` | `business-gerber-data.zip` | Données Gerber métier (un zip ; à décompresser à la racine du dépôt) |

Téléchargement (nécessite un accès en lecture à ce dépôt privé) :

```bash
# 一次拉齐全部资源
gh release download refs-media --dir refs-media

# 或按文件名
gh release download refs-media --pattern 'smt-mes.zip' --dir .
gh release download refs-media --pattern 'yuhua-smt-install.zip' --dir .
gh release download refs-media --pattern 'yuhua-ui.zip' --dir .
gh release download refs-media --pattern 'demo.mp4' --dir .
gh release download refs-media --pattern 'video.zip' --dir .
gh release download refs-media --pattern 'business-gerber-data.zip' --dir .
```

La décompression de `smt-mes.zip` donne `SMT生产管理系统/` ; celle de `video.zip` donne `video/*.mp4` ; celle de `business-gerber-data.zip` donne `111/`, `DS2L02196A/`, `灯板.gbx`. Ces chemins figurent déjà dans `.gitignore` ; ne pas les committer à nouveau. Le manifeste et le SHA256 se trouvent dans `MANIFEST.txt` de la même release.

Cette fois **l'historique Git n'a pas été réécrit** : les anciens commits contiennent encore des pointeurs et objets LFS. Cloner le `main` actuel ne télécharge plus ces blobs ; récupérer le quota LFS de GitHub demanderait un nettoyage d'historique séparé.

## Paquet portable Windows (sans installer Python)

Le programme, Python 64 bits, les modèles OCR et la fenêtre de dessin WinForms sont regroupés dans un dossier que l'on copie sous Windows 10/11 et que l'on lance par double-clic.

Compiler et écraser la prépublication glissante avec une seule commande depuis la racine du dépôt :

```bash
python pack/publish_rolling.py
```

**Chaque fusion dans `main` republie un paquet** ; cela ne tourne que dans l'environnement cloud, pas via GitHub Actions. Un Cloud Agent hébergé par Cursor **n'exécute pas `sessionStart`**, donc `.cursor/hooks.json` compare **`origin/main`** au commit du paquet glissant actuel lors de **`stop` et `afterAgentResponse`** ; si main contient des changements produit non publiés, le hook lance lui-même `python pack/publish_rolling.py --ref origin/main` sur cette machine (délai de 600 secondes). Les branches de fonctionnalité non fusionnées dans main ne sont pas empaquetées. Si le même commit de main a déjà été compilé, il est ignoré. Les journaux de compilation vont sur stderr, le hook n'écrit que du JSON sur stdout.

On obtient `dist/GerberOCR-windows/` et `dist/GerberOCR-windows.zip`, téléversés vers [windows-portable](https://github.com/DireSabbath/gerber-ocr-export/releases/tag/windows-portable) en écrasant le zip de même nom. Compiler sans publier :

```bash
python pack/build_windows_portable.py
```

Sous Windows, décompresser puis double-cliquer sur `GerberOCR.bat`. Ne pas éclater le dossier `runtime`. Aucun Python, pip ou Tesseract préinstallé n'est nécessaire. Il suffit de télécharger `GerberOCR-windows.zip` depuis la page. Chaque compilation réussie écrase le même fichier.
