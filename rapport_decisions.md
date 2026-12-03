# Rapport de décisions — prototype « gardes RI »

> **Date** : nuit du 24 au 25 novembre 2026.
> **Mission initiale** : backbone Python sans GUI du prototype décrit dans
> [`instructions-app.md`](instructions-app.md), testable le lendemain en jouant
> avec les JSON d'entrée, sans GitHub ni `.exe`.
> **Mot d'ordre** : simple, rapide, basique, pas de LLM ni de solveur compliqué.
> **Mise à jour du 25.11.2026** : ajout de la contrainte « au moins un HOPA par
> semaine » (décision 9) ; les résultats de la §12 ont été régénérés avec elle.
> **Mise à jour du 26.11.2026 (v1.2)** : le classeur Excel de la secrétaire devient
> l'entrée principale (`run_excel.py`, adaptateurs `gardes/excel_in.py` et
> `gardes/excel_out.py`). Les **compteurs cumulés de groupe sont supprimés** :
> chaque fichier est autonome et le quota 67/33 est calculé sur ses seuls
> créneaux. Les semaines fériées sont **déclarées à la main** (`Férié ?`) et
> **pré-affectées en premier**, L1 et L2 ensemble ; les crédits fériés sont
> tenus séparément **L1/L2** (colonnes `Fériés ...`). Le rapport de round
> sort en **`.txt`**. Chiffres v1.2 du mode démo : **210/312 = 67,31 %** HOPA,
> **54 semaines HOPA+HOPA / 102 mixtes / 0 HOPB+HOPB**, **CHEF 6 gardes (3 L1 /
> 3 L2)**, **5 fériés par personne standard**. Les §4 et §12 ont été mis à jour
> avec ces chiffres ; les explications du mécanisme de rattrapage cumulé sont
> conservées pour l'historique et signalées comme telles.
> **Mise à jour du 26.11.2026 (v1.3)** : ajout d'une **GUI Windows portable**
> (`gui.py`, `RI-Gardes.exe`) qui exécute le même pipeline et écrit
> `<nom>_completed.xlsx` à côté du fichier choisi. Build reproductible via
> `build_windows.bat` ou GitHub Actions (`.github/workflows/build-windows.yml`).
> Le cœur reste utilisable en ligne de commande.
> **Mise à jour du 30.11.2026 (v1.5)** : en plus du `_completed`, le programme
> écrit `<nom>_NEW-ROUND.xlsx`, un classeur propre pour le round suivant
> (crédits G:J conservés ; semaines, attributions, comptes C:E, `Indispo`,
> `CHEF_dispo` et Bilan institutionnel vidés). Choisir un fichier dont le nom
> contient `completed` déclenche un avertissement (on peut continuer). Le taux
> de CHEF n'est plus fixé à 20 % : la colonne Pourcentage doit contenir
> exactement `Special-XX` (XX entier de 0 à 100), sinon erreur à corriger dans
> le classeur.
> **Mise à jour du 30.11.2026 (v1.6)** : swap manuel. La secrétaire peut
> changer les noms de garde dans un `_completed`, puis « Recalculer après
> modifications » : les crédits sont mis à jour par différence avec le planning
> de référence rangé dans l'onglet caché `_planning_origine`, et le programme
> écrit `_swap_completed` et `_swap_NEW-ROUND`. Le classeur modèle met CHEF à
> `Special-80`.

Ce document recense **toutes les décisions prises là où le cahier des charges
laissait une ambiguïté**, avec la raison du choix et l'endroit où le changer.
Le fonctionnement pratique est dans [`README.md`](README.md).

---

## Résumé des choix structurants

1. **6 rounds de 26 semaines ISO** (2027_H1 → 2029_H2), 2 créneaux par semaine
   (L1 + L2), soit 312 créneaux au total.
2. **67 % HOPA / 33 % HOPB** appliqué aux **créneaux** (pas aux semaines
   entières) : **210/312 = 67,31 %** sur les 3 ans (v1.2, quota calculé par
   fichier).
3. **Équité pondérée par le taux d'activité** : une personne à 80 % fait 80 %
   des gardes d'une personne à 100 %. La **1re ligne est traitée avant la 2e**.
   Un crédit est tenu **séparément par ligne**, pour que la priorité 1re ligne
   ne se dilue pas dans la 2e.
4. **CHEF** : cible = sa part de poids (20 % / 480 % de HOPA) de la charge HOPA,
   soit **6 gardes sur 6 rounds** (≈ 1 par fichier, donc ≤ 20 %),
   réparties **3 L1 / 3 L2**, placé **avant tout le monde**, **non crédité**,
   plafonné par ses semaines de disponibilité, et **plutôt sur des semaines non
   fériées**.
5. **Crédits** : `crédit = gardes faites − cible`, cumulatif, signe positif =
   « a fait trop » (fera moins au round suivant), négatif = « doit des gardes »
   (sera priorisé). Un **compteur fériés** séparé évite de remettre les mêmes
   personnes sur les fériés.
6. **Algorithme simple et déterministe** : glouton semaine par semaine, sans
   hasard, sans solveur. Les écarts résiduels de fin de round (≤ 0,75 garde)
   sont normaux et repris au round suivant.
7. **Au moins un HOPA par semaine** (L1 ou L2), contrainte ajoutée à la demande :
   avec 209 créneaux HOPA pour 156 semaines, cela donne exactement
   **54 semaines HOPA+HOPA, 102 semaines mixtes et 0 semaine HOPB+HOPB**.
   Désactivable via `min_one_hopa_per_week` dans `params.json`.

---

## 1. Périmètre livré

- Cœur Python **stdlib uniquement** ; `openpyxl` uniquement pour les
  adaptateurs Excel (`gardes/excel_in.py`, `gardes/excel_out.py`).
- 6 pipelines indépendants qui s'enchaînent par fichiers JSON :
  `p1_period` → `p2_people` → `p3_chef` → `p4_assign` → `p5_planning` → `p6_credits`.
- Données de démonstration générées : 6 périodes, personnes, disponibilités,
  disponibilités CHEF, crédits initiaux.
- Sorties lisibles : planning JSON + CSV + rapport texte (`.txt`) par round, synthèse
  3 ans.
- **GUI Windows portable** (`gui.py`, `RI-Gardes.exe`) et **entrée/sortie Excel**
  (`gardes/excel_in.py`, `gardes/excel_out.py`) ; LLM, OCR et solveur restent
  hors périmètre.

## 2. Modèle de données retenu

Les 5 inputs du cahier des charges sont représentés ainsi :

| Input du cahier des charges | Fichier(s) |
|---|---|
| Semaines concernées | `data/inputs/periods/<round>.json` |
| Personnes + groupe + % | `data/inputs/people.json` |
| Disponibilités | `data/inputs/availability/<round>.json` |
| Crédits du round précédent | `data/inputs/credits_initial.json` puis `data/output/<round>/06_credits.json` |
| Disponibilités du chef de service CHEF | `data/inputs/chef_availability/<round>.json` |

Plus un fichier de réglages optionnel `data/inputs/params.json` (voir § 13).

Décisions de schéma :

- **Une personne = un `id` stable** (utilisé dans tous les autres fichiers).
  Les vrais noms pourront remplacer les `HOPAa`/`HOPBa` sans changer la logique.
- **Une semaine = une chaîne ISO `AAAA-Wnn`** (`2027-W01`). Pas de dates dans les
  inputs de disponibilité : c'est plus simple à éditer et sans ambiguïté de
  fuseau/dimanche.
- **Les semaines sont explicites** dans le fichier de période (liste `weeks`),
  avec possibilité de donner `start`/`end` à la place. Les jours fériés sont
  listés en clair (`date` + `name`) pour pouvoir en ajouter sans toucher au code.
- **Un seul chef de service CHEF**, rôle `chef`, dans le groupe HOPA. L'application refuse
  zéro ou deux `chef` (message d'erreur explicite).
- **Pourcentages** : de 0 à 100. Un 0 % est accepté (personne en congé/absente) ;
  elle ne reçoit alors aucune garde. Un CHEF à 0 % désactive simplement ses gardes.

## 3. Calendrier et jours fériés

- **Semaines ISO**, du lundi au dimanche. Les 6 rounds sont les 26 semaines ISO
  de chaque semestre 2027/2028/2029 (52 semaines par année, pas de semaine 53
  sur cette période).
- **Jours fériés retenus** : liste suisse simple — 1er janvier,
  Vendredi-Saint, Lundi de Pâques, Ascension, Lundi de Pentecôte, 1er août,
  Noël. Les dates de Pâques sont calculées (algorithme grégorien).
- **Une semaine est « fériée » dès qu'elle contient au moins un jour férié.**
  C'est cette semaine entière qui compte dans le compteur fériés, pas le jour
  précis. Choix assumé : le prototype travaille à la semaine ; un découpage au
  jour serait une évolution (voir § 14).
- **Les spécificités valaisannes** (15 août, 1er novembre, 8 décembre, etc.) ne
  sont **pas** incluses par défaut, car les deux sites n'ont pas la même liste.
  Pour les ajouter : une ligne dans `holidays` du JSON de la période concernée.
- Les fériés qui tombent hors des semaines de la période sont ignorés avec un
  avertissement.

## 4. Décision : 67 % / 33 % sur les créneaux, avec rattrapage cumulé

> **v1.2** : ce mécanisme de rattrapage cumulé est supprimé ; chaque fichier
> calcule son quota sur ses seuls créneaux. Le texte ci-dessous est conservé
> pour l'historique v1.1.


**Décision.** Les 67 % portent sur les **créneaux** (semaine × ligne), pas sur
les semaines entières. Sur une période de `N` semaines, il y a `2N` créneaux ;
le HOPA doit en couvrir `0,67 × 2N`, l'HOPB le reste.

**Pourquoi.** Le texte dit « 67 % des slots » et parle de deux lignes
potentiellement distinctes. Une couverture « par semaine entière » (les deux
lignes du même groupe) donnerait le même total sur 3 ans mais interdirait les
semaines mixtes HOPA/HOPB, alors que rien ne l'interdit dans la description.

**Calcul (pipeline 2).** Pour éviter qu'un arrondi de fin de semestre dérive :

```
créneaux_cumulés   = créneaux déjà traités dans les rounds précédents
cible_HOPA_cumulée = arrondi(0.67 × (créneaux_cumulés + 2N))
quota_HOPA_round   = cible_HOPA_cumulée − créneaux_HOPA_déjà_faits
```

Le quota total est ensuite coupé en deux lignes (moitié-moitié), la ligne qui a
le plus « manqué » de HOPA jusqu'ici recevant l'éventuel créneau impair. Résultat
des quotas HOPA par round : **35 à chaque round** (210 au total en v1.2).

**Conséquence visible.** Le round `2028_H2` affiche **34/52 = 65,4 %** de HOPA :
c'est le round où le cumul rattrape les arrondis, et le round suivant remonte à
67,3 %. Sur les 3 ans : **210/312 = 67,31 %** (v1.2).

**Où changer.** `gardes/p2_people.py` (calcul des quotas), `params.json`
(`hopa_share`). Une couverture « par semaine entière » demanderait de changer la
répartition des créneaux et le choix des personnes : c'est une évolution, pas un
réglage.

## 5. Décision : équité pondérée par le taux d'activité, L1 prioritaire

**Décision.** À l'intérieur de chaque groupe, la cible d'une personne est
proportionnelle à son pourcentage de travail :

```
cible_i(ligne) = créneaux_du_groupe(ligne) × poids_i / Σ poids_groupe
poids_i = percent_i si weight_fairness_by_percent=true, sinon 1 pour tous
```

La **1re ligne est remplie entièrement avant la 2e** (priorité 1 du cahier des
charges), et les crédits sont tenus **par ligne** pour ne pas compenser un
manque de L1 par un excès de L2.

**Pourquoi la pondération.** Le pourcentage de travail est un input : s'il ne
servait pas à moduler la charge, il n'aurait aucune utilité dans le prototype
(les disponibilités sont des semaines entières). En pratique, une personne à
80 % doit faire moins de gardes qu'une personne à 100 %, et c'est ce qu'on
observe : sur 3 ans, les 80 % font **17 L1 + 17 L2**, les 100 % font
**22 L1 + 22 L2** (rapport 0,77 à 0,79 ≈ 80/100).

**Alternative disponible sans coder.** Mettre
`"weight_fairness_by_percent": false` dans `params.json` pour obtenir une
**égalité brute** (même nombre de gardes pour tous, quel que soit le %). C'est le
premier point à trancher demain matin si l'interprétation « égalité stricte »
était la bonne.

**Où changer.** `gardes/p4_assign.py` (`_weight_factor`, `_compute_targets`) et
`params.json`.

## 6. Décision : crédits, report et reporting

**Définition.** Pour chaque personne et chaque ligne :

```
crédit_ligne = Σ_rounds (gardes_faites_ligne − cible_ligne)
```

- Crédit **positif** : la personne a fait plus que sa part → elle fera moins au
  round suivant (elle est pénalisée dans le score de choix).
- Crédit **négatif** : elle doit des gardes → elle est priorisée.
- Le crédit est **cumulatif** : il ne se remet pas à zéro entre les rounds.
- **CHEF n'est jamais crédité** (règle explicite du cahier des charges). Ses
  gardes comptent néanmoins dans les quotas HOPA et dans les statistiques.

**Crédit fériés.** En plus du crédit par ligne, un compteur `holiday_credit`
compte les semaines fériées déjà faites, tenu séparément L1/L2. Il est utilisé
comme **pénalité** quand la semaine à pourvoir est fériée, avec le poids
`holiday_weight` (0,2 par défaut) ; la pré-affectation choisit la paire qui
minimise le maximum du compteur. **En fin de round, le programme retire à tout
le monde le minimum du compteur** (les deux lignes ensemble, CHEF exclu) : seul
l'écart entre personnes a un sens, donc `0` signifie « au niveau de la personne
la moins servie ». Ce retrait ne change aucune décision de placement ; il évite
seulement d'afficher 8 au lieu de 1 après quelques années. Conséquence : tant
qu'une personne reste à 0 (nouveau venu, ou retardataire qui n'a pas encore fait
de férié), rien n'est retiré et les compteurs des autres montent — c'est le
signal qu'un écart reste à régler. Dans le classeur, un nouveau venu se met
**au niveau du groupe** (colonnes I/J), pas à 0.

**Reporting.** Le rapport de round (`rapport.txt`) et `06_credits.json` :

- affichent pour chacun `fait/cible` en L1 et L2, le crédit L1/L2, le compteur
  fériés et un statut ;
- listent les personnes **sous leur cible sur le round** (même de 0,1 garde) ;
- signalent comme **« retard »** celles dont le crédit cumulé dépasse **−1,0**
  garde (seuil choisi pour ne pas signaler du simple arrondi), avec un message
  « à prioriser au prochain round » ;
- la synthèse 3 ans montre les crédits résiduels (≤ 0,75 garde dans la démo) et
  rappelle qu'ils sont repris automatiquement.

**Pourquoi ce seuil.** Les cibles sont fractionnaires (ex. 3,70) et les gardes
sont entières : un écart de ±0,7 est inévitable à la fin d'un round. Signaler
tout écart non nul noierait le vrai message. Le détail « sous la cible ce
round » reste disponible pour l'analyse fine.

**Où changer.** `gardes/p6_credits.py` (seuils `_status`, calcul), et
`holiday_weight` dans `params.json`.

## 7. Décision : le chef de service CHEF

Le cahier des charges dit : « il fait entre 0 et 20 % max en pourcentage de
travail, il est le premier de tout le monde à poser les gardes, si possible on
lui donne les 20 % dès le début sinon le max selon ses dispos, on ne le crédite
pas, moitié-moitié entre 1re et 2e ligne ».

**Décision retenue.**

- **Sa cible est calculée comme pour les autres** : part de son poids dans le
  poids HOPA total (`20 / (80+100+80+100+100+20) = 20/480 = 4,17 %`) de la
  charge HOPA cumulée. Sur 6 rounds, cela donne **6 gardes** (3 L1 + 3 L2, un par fichier), soit
  **20,5 % de la charge d'un 100 %** (44 gardes) : l'ordre de grandeur
  « 20 % max » est donc respecté, sans traiter CHEF comme 20 % de semaines.
- **Placé en premier** (pipeline 3), avant toute autre personne.
- **Moitié-moitié** : la ligne est choisie à chaque garde en fonction du cumul de
  ses gardes L1/L2 (il prend la ligne où il en a le moins ; égalité → L1). Sur 6 rounds, 3 L1 / 3 L2.
- **Non crédité** : `credit_l1 = credit_l2 = holiday_credit = 0` ; les compteurs
  de gardes faites sont quand même tenus pour les statistiques.
- **Plafonné par ses disponibilités** : si sa cible est 2 et qu'il n'a qu'une
  semaine disponible, il fait 1 garde + avertissement (cas volontaire en
  `2028_H2`). S'il a 0 semaine, il fait 0.
- **Évite les fériés** si possible (`chef_prefer_non_holiday`) : il est peu
  disponible, et les fériés sont mieux répartis entre les personnes créditées.

**Pourquoi pas « 20 % des semaines ».** Cette lecture donnerait ~5 gardes par
semestre (10 créneaux), soit beaucoup plus qu'un mi-temps à 20 %, et viderait la
contrainte « max 20 % de travail ». La lecture « part de charge » donne 6 gardes
sur 6 rounds (1 par fichier), cohérente avec le reste du modèle.

**Où changer.** `gardes/p2_people.py` (cible et répartition des lignes),
`gardes/p3_chef.py` (choix des semaines), `params.json`
(`chef_prefer_non_holiday`). Pour une autre lecture du 20 %, c'est la formule
`chef_share` de `p2_people.py` qu'il faut modifier.

## 8. Décision : disponibilités à la semaine

- Les disponibilités sont déclarées **par semaine ISO**, pas par jour. Le
  prototype répartit des semaines entières ; c'est le grain le plus simple et
  suffisant pour tester la logique.
- CHEF déclare ses **semaines disponibles** (et non des jours) pour la même
  raison. Le champ s'appelle `available_weeks`.
- Une personne non listée dans `unavailable` est disponible partout.
- Une semaine hors période est ignorée avec un avertissement.
- Une personne à 0 % est disponible mais ne reçoit aucune garde.

**Limite assumée.** La vraie app devra probablement gérer des jours (week-ends,
jours de repos hebdomadaire, jours fériés). Voir § 14.

## 9. Décision : algorithme d'affectation (glouton simple)

**Principe.** Pour chaque ligne (L1 puis L2) :

1. Calculer les cibles par personne (voir § 5), corrigées du crédit.
2. Trier les semaines à pourvoir en commençant par les **plus contraintes**
   (celles où le moins de personnes sont disponibles) : cela évite de bloquer
   une personne rare sur une semaine facile.
3. Pour chaque créneau, choisir la personne **la plus « en retard »** par
   rapport à sa cible :

```
score = (fait + crédit − cible) / cible
        + holiday_weight × (crédit_fériés + fériés_faits) / poids   [si semaine fériée]
```

   Plus le score est bas, plus la personne est prioritaire. Départage : moins de
   gardes déjà faites dans le round, puis `id` (déterminisme).
4. **Plafonds de groupe** : un créneau HOPA ne peut être attribué que si le quota
   HOPA de la ligne n'est pas atteint (idem HOPB). Les quotas des deux groupes
   font exactement le nombre de créneaux ; si les disponibilités le permettent,
   ils sont donc respectés exactement.
5. Si aucune personne n'est disponible sous les plafonds (données très
   contraintes), on **relâche le plafond** pour ne pas laisser un créneau vide,
   avec un avertissement. Le cumul des compteurs rattrape l'écart au round
   suivant.
6. Si vraiment personne n'est disponible, le créneau reste vide et l'avertissement
   le dit ; le pipeline 5 le signale dans `validation.errors`. C'est arrivé dans
   un test synthétique volontaire, jamais avec les données de démo.

**Une personne ne peut pas faire L1 et L2 la même semaine** : c'est une
contrainte dure (une semaine = une garde par personne). Elle est vérifiée dans
le pipeline 5.

**Au moins un HOPA par semaine (contrainte ajoutée le 25.11).** Si la L1 d'une
semaine est HOPB, la L2 est forcée à un HOPA ; ces semaines sont traitées en
premier pour ne pas épuiser le quota HOPA avant. Comme le HOPA a 209 créneaux
pour 156 semaines, la structure devient mécaniquement : **54 semaines
HOPA+HOPA, 102 semaines mixtes et 0 semaine HOPB+HOPB** (dans la démo). Sans la contrainte, on avait 16 semaines
HOPB+HOPB sur 156.

La contrainte est un paramètre : `min_one_hopa_per_week` (`true` par défaut)
dans `params.json`. Si aucun HOPA n'est disponible une semaine donnée (les 5
absents), elle est impossible : on relâche, on place le HOPB disponible, et on
émet un avertissement + une erreur de validation dans `05_planning.json`
(testé). Cela n'arrive pas avec les données de démo.

**Déterminisme.** Aucun aléatoire : à entrées égales, le planning est identique.
Les données de démo utilisent une graine fixe (mais seulement pour générer les
disponibilités).

## 10. Décision : 6 pipelines éditables, pas un gros programme

**Décision.** Chaque étape est un module avec une fonction `run()` pure, qui lit
des dictionnaires et renvoie un dictionnaire ; l'orchestrateur écrit les JSON.
On peut :

- relancer un round complet (`run_round.py`) ;
- relancer la chaîne des 6 rounds (`run_rounds.py`) ;
- reprendre à n'importe quelle étape (`--from p3`) en réutilisant les JSON déjà
  produits ;
- éditer un JSON intermédiaire et relancer la suite.

**Pourquoi.** C'est exactement la demande « multiples pipelines qui s'enchaînent
et sont individuellement éditables ». Cela permet de tester le placement CHEF
(`--to p3`), la répartition seule (`--from p4`), ou de forcer une attribution à
la main dans `03_schedule_chef.json`.

**Attention.** `05_planning.json` est une **vue** calculée depuis
`04_schedule.json`. Pour changer une attribution, éditer `04` puis
`--from p5` (ou éditer `05` puis `--from p6`). Les cibles sont recopiées dans
`05` pour que `p6` puisse recalculer les crédits même après édition manuelle.

## 11. Décisions de forme

- **Français** pour les messages, rapports et commentaires ; identifiants de code
  en anglais simple.
- **JSON UTF-8, indenté**, ordre stable ; clés `_comment` dans les inputs pour
  l'auto-documentation.
- **CSV** séparé par `;`, encodé UTF-8 avec BOM, pour ouverture directe dans
  Excel francophone.
- **Cœur sans dépendance externe** : `json`, `datetime`, `csv`, `argparse`,
  `random` (uniquement pour générer les données de démo), `pathlib` ;
  `openpyxl` uniquement pour les adaptateurs Excel.
- **Dépôt GitHub privé** ; l'`.exe` Windows est construit par GitHub Actions
  (`build_windows.bat` en local).

## 12. Ce qui a été vérifié (tests effectués)

Exécution de référence : `.venv/bin/python run_rounds.py` avec les données de
démo.

| Contrôle | Résultat |
|---|---|
| 6 rounds × 26 semaines | 156 semaines, **312 créneaux** |
| Créneaux pourvus | **312/312**, aucun vide |
| Part HOPA | **210/312 = 67,31 %** (cible 67 %) |
| Quotas par ligne | L1 : 108 HOPA / 48 HOPB ; L2 : 102 HOPA / 54 HOPB |
| Semaines sans HOPA | **0/156** (contrainte `min_one_hopa_per_week`) |
| Structure hebdomadaire | 54 HOPA+HOPA, 102 mixtes, **0 HOPB+HOPB** |
| CHEF | **6 gardes** (3 L1, 3 L2), 0 férié, crédit 0 |
| Fériés | **40 créneaux** répartis sur les 8 personnes standard (5 chacun) |
| Validation `p5` | `ok = true` sur les 6 rounds (pas de doublon, pas d'indispo violée) |
| Crédits résiduels | max **0,52 garde**, stable d'un round à l'autre (pas de dérive) |
| Personnes en retard (> 1 garde) | aucune |

Tests complémentaires effectués :

- ajout d'une personne `HOPAf` à 50 % → cibles recalculées, crédits cohérents ;
- CHEF à 0 % → aucune garde CHEF, pas d'erreur ;
- crédit de départ `+2 L1` pour une personne → moins de L1, plus de L2 ; avec
  `holiday_credit_l1 = 2`, elle est aussi évitée sur les fériés ;
- disponibilités rendant un quota impossible → avertissement « quota relâché »,
  créneaux remplis avec les personnes disponibles, pas de crash ;
- placement manuel dans `03_schedule_chef.json` → conservé par `--from p4`,
  quotas et crédits recalculés ;
- contrainte « au moins un HOPA par semaine » : 0 semaine à 2 HOPB sur les 6
  rounds, désactivation via le paramètre testée, et cas « tous les HOPA
  indisponibles » → avertissement + erreur de validation, pas de crash ;
- `--from p3`, `--from p4`, `--from p6`, `--to p3`, `--start 2028_H1` ;
- GUI Windows : `gardes/excel_pipeline.process()` testé et `_completed.xlsx`
  généré ; build `.exe` par GitHub Actions ;
- fichier manquant / JSON invalide → message d'erreur clair, code de sortie 2.

L'avertissement CHEF de `2028_H2` est **volontaire** : ce round n'a qu'une semaine
de disponibilité CHEF pour une cible de 2, ce qui teste le « max selon ses
dispos ».

## 13. Points non tranchés — à discuter demain

| Sujet | Choix actuel | Alternative / comment changer |
|---|---|---|
| « Nombre égal » de gardes | pondéré par le % de travail | `weight_fairness_by_percent: false` dans `params.json` |
| 67 % des créneaux vs des semaines | créneaux (semaines mixtes possibles) | changer la répartition dans `p2_people.py` |
| Signification du 20 % d'CHEF | part de charge (6 gardes/6 rounds) | autre formule `chef_share` dans `p2_people.py` |
| Appariement hebdomadaire HOPA/HOPB | **au moins un HOPA par semaine** (0 semaine à 2 HOPB) | `min_one_hopa_per_week: false` dans `params.json` |
| Fériés | liste suisse, semaine entière | éditer `holidays` des périodes ; poids `holiday_weight` |
| 2e ligne « pas toujours activée » | toujours pourvue | ajouter un flag d'activation par semaine (évolution) |
| Disponibilités par jour | par semaine | grosse évolution (calendrier jour par jour) |
| Compteur fériés | incrémenté par férié, normalisé au minimum en fin de round ; poids 0,2 | `holiday_weight` (0 = ignoré) |
| Seuil « en retard » | 1,0 garde de crédit cumulé | constante `1.0` de `_status` dans `p6_credits.py` |
| Fériés valaisans | non inclus en mode JSON | en mode Excel, `Férié ?` tranche ; sinon ajouter les dates dans les JSON |

## 14. Limites et évolutions naturelles

- **GUI / `.exe`** : une GUI Windows portable (`gui.py`, `RI-Gardes.exe`) est
  fournie ; le cœur reste utilisable en CLI. Pas d'installateur ni de signature
  de code (SmartScreen peut avertir).
- **Import/export Excel** : supporté via `gardes/excel_in.py` et
  `gardes/excel_out.py` ; les JSON restent la représentation interne et le mode
  démo.
- **Pas de solveur optimal** : le glouton donne de très bons résultats sur les
  données de démo, mais ne garantit pas l'optimum mathématique. Les crédits
  rattrapent les écarts.
- **Pas de gestion jour par jour** : week-ends, jours fériés, repos
  hebdomadaire, échanges de gardes ne sont pas modélisés finement.
- **Pas de contraintes légales** (repos de sécurité, temps de travail, etc.).
- **Pas de notion de « 2e ligne désactivée »** ni de garde de week-end distincte.
- **Un seul CHEF** et **deux groupes** HOPA/HOPB : le code lève une erreur claire
  si la structure change.
- **Identifiants vs noms** : les noms réels pourront remplacer les libellés ;
  les `id` doivent rester stables pour que les crédits suivent les personnes.

## 15. Où modifier quoi (aide-mémoire)

| Je veux… | Fichier |
|---|---|
| changer les personnes, groupes, % | `data/inputs/people.json` |
| changer la part HOPA, le poids fériés, l'égalité brute, la contrainte HOPA/semaine | `data/inputs/params.json` |
| changer les semaines ou les fériés d'un round | `data/inputs/periods/<round>.json` |
| ajouter une indisponibilité | `data/inputs/availability/<round>.json` |
| changer les semaines dispo d'CHEF | `data/inputs/chef_availability/<round>.json` |
| donner des crédits de départ | `data/inputs/credits_initial.json` |
| forcer une personne sur un créneau | `data/output/<round>/03_schedule_chef.json` puis `--from p4` |
| changer une attribution du planning | `data/output/<round>/04_schedule.json` puis `--from p5` |
| changer la formule des quotas | `gardes/p2_people.py` |
| changer l'ordre/le score d'affectation | `gardes/p4_assign.py` |
| changer le calcul des crédits/le seuil | `gardes/p6_credits.py` |
| changer la liste des fériés par défaut | `gardes/weeks.py` (`_FIXED_HOLIDAYS`, `_EASTER_OFFSETS`) et `bootstrap_data.py` |

---

*Bon test demain matin. Si une décision ne te va pas, dis-moi laquelle et je
modifie le code ou les données en conséquence.*
