# radiology-multicenter-oncall-scheduler — attribution équitable des gardes de radiologie multicentrique

> **Données anonymisées.** Ce dépôt est la version publique d'un outil utilisé
> en interne. Les deux hôpitaux s'appellent ici `HOPA` (site principal, 67 %
> des gardes) et `HOPB` (site partenaire, 33 %), le chef de service `CHEF`, et
> toutes les personnes et indisponibilités du classeur d'exemple sont fictives.

Prototype **Python** de la répartition des gardes de Radiologie
Interventionnelle, avec une **GUI Windows portable** (`RI-Gardes.exe`). Il prend
soit le **classeur Excel** de la secrétaire, soit des fichiers **JSON** (les 5
inputs décrits dans `instructions-app.md`), passe par
**6 pipelines** qui s'enchaînent, et sort un planning (qui fait quelle semaine,
L1/L2) et les crédits de garde à reporter au fichier suivant.

- Cœur en **bibliothèque standard** ; `openpyxl` est la seule dépendance, et
  uniquement pour les adaptateurs Excel.
- Pas de hasard : mêmes entrées → même planning.
- Données de démonstration : **6 rounds de 26 semaines** (2027_H1 → 2029_H2).
- Décisions prises là où le cahier des charges était ouvert :
  voir **[`rapport_decisions.md`](rapport_decisions.md)**.

---

## Démarrage rapide

Python 3.9+ ; créer le venv puis installer `openpyxl` :

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Depuis ce dossier, avec le fichier Excel de la secrétaire :

```bash
.venv/bin/python run_excel.py --input exemple_planning_2027_H1.xlsx
```

ou, pour la démo JSON des 6 rounds :

```bash
source .venv/bin/activate          # optionnel
python run_rounds.py               # les 6 rounds + synthèse 3 ans
```

ou sans activer le venv :

```bash
.venv/bin/python run_rounds.py
```

Un seul round (les crédits du round précédent sont repris automatiquement s'ils
existent) :

```bash
.venv/bin/python run_round.py --round 2027_H1
.venv/bin/python run_round.py --round 2027_H2
```

À regarder en priorité après un run.

**Mode Excel** (`run_excel.py`) — tout est dans `data/output/excel_<nom>/` :

- `<nom>_rempli.xlsx` : la copie remplie du classeur ;
- `<nom>_NEW-ROUND.xlsx` : le classeur propre pour le round suivant (crédits conservés) ;
- `rapport.txt` : le rapport du round ;
- `05_planning.json` / `06_credits.json` : les étapes intermédiaires (debug).

**Mode JSON** (`run_round(s).py`) :

- `data/output/<round>/05_planning.json` : qui fait quoi, semaine par semaine ;
- `data/output/<round>/06_credits.json` : crédits à réinjecter au round suivant ;
- `data/output/<round>/rapport.txt` : tableau lisible du round ;
- `data/output/<round>/planning.csv` : le même planning dans Excel (séparateur `;`) ;
- `data/output/synthese_3ans.md` : bilan des 6 rounds (part HOPA, écarts, fériés) ;
- `data/output/planning_3ans.csv` : les 156 semaines des 3 ans dans un seul CSV.

Pour tout régénérer à partir de zéro (écrase les inputs de démo) :

```bash
.venv/bin/python bootstrap_data.py --force
.venv/bin/python run_rounds.py
```

---

## Entrée Excel (recommandée) — fichier de la secrétaire

Le classeur `Planning_RI_...xlsx` (5 onglets) est la source de vérité : le
programme le lit, remplit une **copie** et n'écrase jamais l'original.

```bash
.venv/bin/python run_excel.py --input exemple_planning_2027_H1.xlsx
```

Sorties (dans `data/output/excel_<nom>/`) :

- `<nom>_rempli.xlsx` : la copie remplie (Planning C:F, Bilan médecins C:E et
  G:J, Bilan institutionnel B:D) ;
- `rapport.txt` : le rapport du round en texte brut ;
- `01..06_*.json` et `planning.csv` : les étapes intermédiaires, pour debug.

Mapping des onglets :

| Onglet | Rôle |
|---|---|
| `Planning hebdomadaire` | semaines (A/B), affectations (C:F), colonne `Férié ?` (G) |
| `Bilan médecins` | médecins, institution, %, crédit L1/L2 (G/H), fériés L1/L2 (I/J) |
| `Indispo` | toute cellule non vide = médecin indisponible toute la semaine |
| `CHEF_dispo` | `y` = semaine où CHEF accepte une garde |
| `Bilan institutionnel` | récapitulatif HOPA/HOPB/non pourvue + statut `OK` (écrit par le programme) |

Conventions lues dans le classeur :

- `Pourcentage = "Special-XX"` identifie CHEF et donne son taux (XX = entier de
  0 à 100, ex. `Special-20`). Le format est strict : `Special` seul, `special-20`,
  `Special 20` ou `Special-120` sont refusés avec un message d'erreur, à corriger
  dans le classeur ;
- `Crédit Première/Deuxième Ligne` (G/H) sont des **crédits signés** :
  positif = a fait trop. Le programme les relit au fichier suivant et les
  réécrit à la fin ;
- `Fériés Première/Deuxième Ligne` (I/J) sont un **compteur de semaines fériées**
  (jamais négatif), tenu séparément L1/L2. En fin de round, le programme retire
  à tout le monde le compteur de la personne la moins servie : seul l'écart
  entre personnes compte, et la colonne reste lisible ;
- les semaines fériées sont **déclarées à la main** dans `Férié ?` (pas de
  calendrier) ;
- plus de compteurs cumulés de groupe : le quota HOPA/HOPB est calculé sur les
  seuls créneaux du fichier (67 % → 28 HOPA sur 42 créneaux dans le fichier test).

Le programme pré-affecte les semaines fériées **avant** le reste, L1 et L2
ensemble, pour éviter de concentrer les fériés sur les mêmes personnes. Il fait
au mieux avec les disponibilités fournies : si une répétition est inévitable,
elle est signalée et le compteur fériés de la personne augmente — le programme
ne demande jamais de modifier les disponibilités.

Pour que CHEF alterne L1/L2 d'un fichier à l'autre, repartir de la **copie
remplie** : les colonnes C/D de sa ligne servent d'historique. Sur un template
vierge, CHEF démarre en L1.

---

## GUI Windows portable (`RI-Gardes.exe`)

Pour un usage sans ligne de commande, `gui.py` est empaqueté en un `.exe`
portable par GitHub Actions (`.github/workflows/build-windows.yml`).

- Télécharger l'artifact `RI-Gardes-windows` de la dernière exécution du
  workflow (onglet **Actions**), ou construire sous Windows avec
  `build_windows.bat` → `dist\RI-Gardes.exe`.
- Double-clic sur l'exe : aucune installation, aucune dépendance.
- « Ouvrir un fichier Excel… » : le sélecteur s'ouvre sur le **Bureau**.
- Le programme écrit deux fichiers dans le dossier du fichier choisi ;
  aucun rapport n'est affiché :
  - `<nom>_completed.xlsx` : la copie remplie (planning du round) ;
  - `<nom>_NEW-ROUND.xlsx` : classeur **propre pour le round suivant**. Il garde
    les médecins, pourcentages et crédits (`Crédit` / `Fériés` L1/L2, G:J) du
    `_completed`, mais vide les comptes du round (C:E, CHEF compris), les
    semaines, les attributions, `Férié ?`, `Indispo`, `CHEF_dispo` et le
    `Bilan institutionnel`. Il suffit d'y saisir les nouvelles semaines et
    disponibilités puis de le traiter.
- Si le nom du fichier choisi contient `completed`, une fenêtre d'avertissement
  demande confirmation (c'est normalement un fichier de sortie) ; on peut
  continuer quand même.
- **Modifications manuelles (swap)** : ouvrir le `_completed.xlsx` dans Excel,
  changer **uniquement** les noms des colonnes `Première ligne` / `Deuxième
  ligne` du planning (échanger, vider, mettre un autre médecin), enregistrer et
  fermer le fichier, puis cliquer « Recalculer après modifications… ». Le
  programme écrit `<nom>_swap_completed.xlsx` (crédits, comptes et bilans mis à
  jour, colonnes Institution remplies d'après le nom) et
  `<nom>_swap_NEW-ROUND.xlsx`. On peut recommencer sur le `_swap_completed`
  (il est alors écrasé).
  - erreurs bloquantes (avec la cellule) : nom inconnu, même médecin en L1 et
    L2 la même semaine, semaines modifiées ;
  - simples avertissements : médecin déclaré indisponible, CHEF hors de ses
    semaines, garde vide, semaine sans HOPA ;
  - les crédits sont mis à jour par différence avec le planning de référence,
    rangé dans un onglet caché `_planning_origine` du `_completed` ; un
    `_completed` produit avant la v1.6 n'en a pas : relancer le traitement.
- L'exe n'est pas signé : Windows SmartScreen peut demander
  « Informations complémentaires > Exécuter quand même ».

La GUI appelle `gardes/excel_pipeline.py`, qui exécute le même pipeline que
`run_excel.py` (sans écrire les JSON intermédiaires).

---

## Le pipeline en 6 étapes

Chaque étape lit un ou plusieurs JSON et écrit **son propre JSON**. On peut donc
inspecter, modifier puis relancer une étape sans tout recalculer.

| Étape | Rôle | Entrées | Sortie |
|---|---|---|---|
| `p1_period` | semaines ISO, dates, jours fériés (dates ou semaines déclarées) | `periods/<round>.json` | `01_period.json` |
| `p2_people` | personnes, dispo, crédits, quotas 67/33, cible CHEF | `people.json`, `availability/`, `chef_availability/`, crédits, `params.json` | `02_people.json` |
| `p3_chef` | place CHEF en premier (L1/L2) | `01`, `02` | `03_schedule_chef.json` |
| `p4_assign` | pré-affecte les fériés, puis répartit le reste (L1 puis L2, ≥ 1 HOPA/semaine) | `01`, `02`, `03`, paramètres | `04_schedule.json` |
| `p5_planning` | planning final + contrôles | `01`, `02`, `04` | `05_planning.json` + CSV |
| `p6_credits` | crédits (L1/L2 + fériés L1/L2), rapport `.txt` | `01`, `02`, `05`, crédits précédents | `06_credits.json` + `rapport.txt` |

> En mode JSON, le fichier `06_credits.json` d'un round est **l'entrée crédits**
> du round suivant. `run_rounds.py` fait ce chaînage ; `run_round.py` le fait
> aussi automatiquement si le round précédent a déjà été calculé. En mode Excel,
> l'état est porté par les colonnes `Crédit ...` et `Fériés ...` du classeur (G/H/I/J).

---

## Arborescence

```
radiology-multicenter-oncall-scheduler/
├── .venv/                       # venv local (stdlib + openpyxl)
├── data/
│   ├── inputs/
│   │   ├── people.json          # personnes, groupe, %
│   │   ├── params.json          # réglages (part HOPA, poids fériés, ...)
│   │   ├── credits_initial.json # crédits de départ (zéros pour le 1er round)
│   │   ├── periods/             # 1 fichier par round : semaines + fériés
│   │   ├── availability/        # 1 fichier par round : indisponibilités
│   │   └── chef_availability/     # 1 fichier par round : semaines dispo CHEF
│   └── output/
│       ├── 2027_H1/ ... 2029_H2/   # sorties de chaque round
│       ├── excel_<nom>/            # sorties du classeur Excel (copie + rapport)
│       ├── planning_3ans.csv       # planning complet des 3 ans
│       └── synthese_3ans.{json,md}
├── gardes/                      # code du pipeline (p1..p6, runner, résumé)
│   ├── excel_in.py              # adaptateur Excel -> JSON
│   ├── excel_out.py             # copie remplie du classeur
│   ├── swap.py                  # recalcul des crédits après modification manuelle
│   └── excel_pipeline.py        # pipeline complet en mémoire (GUI)
├── gui.py                       # GUI Windows (tkinter)
├── build_windows.bat            # build local du .exe Windows
├── .github/workflows/           # build Windows via GitHub Actions
├── run_excel.py                 # lance tout depuis le classeur Excel
├── run_round.py                 # lance un round
├── run_rounds.py                # lance les 6 rounds chaînés
├── bootstrap_data.py            # (re)génère les inputs de démo
├── README.md
├── rapport_decisions.md
└── instructions-app.md
```

---

## Les inputs (JSON)

Les clés `_comment` sont ignorées par le programme : elles servent de mémo.
Tous les chemins sont relatifs au dossier du projet.

### 1. Personnes — `data/inputs/people.json`

```json
{
  "people": [
    {"id": "HOPAa", "name": "HOPA a", "group": "HOPA", "percent": 80, "role": "standard"},
    {"id": "HOPAchef", "name": "CHEF (chef de service HOPA)", "group": "HOPA", "percent": 20, "role": "chef"},
    {"id": "HOPBa", "name": "HOPB a", "group": "HOPB", "percent": 80, "role": "standard"}
  ]
}
```

- `id` : identifiant unique utilisé partout ailleurs ;
- `group` : `HOPA` ou `HOPB` ;
- `percent` : taux d'activité (35, 50, 80, 100…) ;
- `role` : `standard`, ou `chef` pour le chef de service HOPA (exactement **un** `chef`).

### 2. Paramètres — `data/inputs/params.json`

```json
{
  "hopa_share": 0.67,
  "holiday_weight": 0.2,
  "chef_prefer_non_holiday": true,
  "weight_fairness_by_percent": true,
  "min_one_hopa_per_week": true
}
```

- `hopa_share` : part des créneaux couverte par le HOPA (0.67) ;
- `holiday_weight` : poids de la pénalité fériés **résiduelle**. Les semaines
  fériées sont d'abord pré-affectées ; ce poids ne sert qu'en secours si un
  créneau férié n'a pas pu être pré-affecté (0 = ignoré) ;
- `chef_prefer_non_holiday` : CHEF évite les semaines fériées si possible ;
- `weight_fairness_by_percent` : `true` = les 80 % font 80 % des gardes d'un
  100 % ; `false` = tout le monde à égalité stricte (même nombre de gardes) ;
- `min_one_hopa_per_week` : `true` = chaque semaine a **au moins un HOPA**
  (L1 ou L2), donc jamais deux HOPB ; `false` = ancien comportement (quotas
  seuls, des semaines à 2 HOPB possibles).

### 3. Période — `data/inputs/periods/<round>.json`

```json
{
  "round_id": "2027_H1",
  "round_index": 1,
  "label": "2027 – Semestre 1",
  "weeks": ["2027-W01", "2027-W02", "...", "2027-W26"],
  "holidays": [
    {"date": "2027-03-26", "name": "Vendredi-Saint"}
  ]
}
```

On peut aussi donner `"start": "2027-01-04", "end": "2027-07-04"` (dates ISO)
au lieu de la liste `weeks`, ou `"holiday_weeks": ["2027-W12", ...]` pour des
semaines fériées déclarées à la main (c'est ce que fait l'adaptateur Excel avec
la colonne `Férié ?`). Une semaine est dite « fériée » si elle contient un de
ces jours, ou si elle est listée dans `holiday_weeks`.

### 4. Disponibilités — `data/inputs/availability/<round>.json`

```json
{
  "round_id": "2027_H1",
  "unavailable": {
    "HOPAa": ["2027-W03", "2027-W04"],
    "HOPBb": ["2027-W12"]
  }
}
```

Une personne absente de la liste est considérée disponible partout.

### 5. Disponibilités du chef de service CHEF — `data/inputs/chef_availability/<round>.json`

```json
{
  "round_id": "2027_H1",
  "chef_id": "HOPAchef",
  "available_weeks": ["2027-W02", "2027-W05", "2027-W07"]
}
```

CHEF n'est placé que sur ces semaines ; si sa cible ne tient pas, il reçoit le
maximum possible et un avertissement est émis (cas volontaire en `2028_H2`).

### 6. Crédits — `data/inputs/credits_initial.json` (ou `06_credits.json`, ou les colonnes `Crédit ...` / `Fériés ...` du classeur)

```json
{
  "chef_history": {"l1": 0, "l2": 0},
  "people": {
    "HOPAa": {"credit_l1": 1.0, "credit_l2": 0.0,
              "holiday_credit_l1": 0.0, "holiday_credit_l2": 0.0}
  }
}
```

Convention : **crédit positif = la personne a fait trop de gardes** (elle en
fera moins au round suivant) ; **négatif = elle en doit** (elle sera priorisée).
Les gardes tombées sur semaine fériée sont comptées à part
(`holiday_credit_l1` / `holiday_credit_l2`) pour éviter de remettre les mêmes
personnes sur les fériés. Ce compteur est un entier, jamais négatif, et le
programme lui retire le minimum de l'équipe en fin de round : `0` signifie
« au niveau de la personne la moins servie », pas « n'a jamais fait de férié ».
Un nouveau venu se met donc au niveau du groupe (et non à 0).

---

## Commandes utiles

```bash
# Depuis le classeur Excel de la secrétaire
.venv/bin/python run_excel.py --input exemple_planning_2027_H1.xlsx

# Mode JSON : tous les rounds, crédits chaînés, synthèse 3 ans
.venv/bin/python run_rounds.py

# Reprendre au 3e round en réutilisant les crédits du 2e
.venv/bin/python run_rounds.py --start 2028_H1

# Un round seul, avec les crédits d'un autre fichier
.venv/bin/python run_round.py --round 2027_H1 \
    --credits data/inputs/credits_initial.json

# Recalculer seulement à partir de l'étape 3 (réutilise 01 et 02 existants)
.venv/bin/python run_round.py --round 2027_H1 --from p3

# S'arrêter à l'étape 3 et regarder le placement CHEF
.venv/bin/python run_round.py --round 2027_H1 --to p3
```

Après un `--from pN`, les fichiers des étapes précédentes sont relus depuis
`data/output/<round>/`. On peut donc :

- éditer `03_schedule_chef.json` (forcer une personne sur un créneau) puis
  `--from p4` ;
- éditer `04_schedule.json` puis `--from p5` (le planning et les crédits sont
  recalculés à partir de vos modifications) ;
- éditer `02_people.json` puis `--from p3` (cas avancé : pour les crédits, le
  pipeline 6 repart du fichier de crédits d'entrée, pas des valeurs recopiées
  dans `02`).

> `05_planning.json` est une vue du planning. Pour changer une attribution, il
> vaut mieux éditer `04_schedule.json` puis relancer `--from p5` ; si vous
> éditez directement `05_planning.json`, relancez `--from p6`.

---

## Scénarios de test pour demain matin

1. **Changer un taux d'activité.** Mettre `HOPAb` à `80` dans `people.json`,
   relancer `run_rounds.py`. Les cibles de `HOPAb` baissent (et celles des autres
   HOPA montent) ; les crédits restent petits.
2. **Ajouter une indisponibilité.** Ajouter `"2027-W10"` à `HOPAa` dans
   `availability/2027_H1.json`, relancer le round 1 : `HOPAa` n'apparaît plus en
   W10, et le crédit se rééquilibre sur les autres semaines.
3. **Vérifier la contrainte HOPA/semaine.** Dans `05_planning.json`, aucune
   semaine ne doit avoir L1 et L2 toutes les deux en HOPB. Pour revenir à
   l'ancien comportement (quotas seuls), mettre
   `"min_one_hopa_per_week": false` dans `params.json`.
4. **Donner un crédit de départ.** Mettre `"credit_l1": 2` pour `HOPAa` dans
   `credits_initial.json`, relancer `run_round.py --round 2027_H1` : il fait
   moins de L1. Ajouter aussi `"holiday_credit_l1": 2` pour le pénaliser sur les
   semaines fériées.
5. **Tester la priorité 1re ligne.** Comparer les colonnes L1 du `rapport.txt` :
   les écarts entre personnes d'un même groupe doivent rester inférieurs à 1
   garde, à taux d'activité égal.
6. **Tester l'égalité brute (sans pondération).** Mettre
   `"weight_fairness_by_percent": false` dans `params.json`, relancer : les
   personnes à 80 % et 100 % font alors le même nombre de gardes.
7. **Tester le chef de service CHEF.** Regarder `03_schedule_chef.json` et la ligne CHEF du
   rapport : il est placé avant tout le monde, plutôt sur des semaines non
   fériées, et son crédit reste à 0.
8. **Tester un round intermédiaire.** `run_round.py --round 2027_H2` reprend
   automatiquement les crédits de `2027_H1`.

---

## Format des sorties

- `01_period.json` : semaines (lundi/dimanche), fériés, `holiday_weeks`,
  `n_weeks`.
- `02_people.json` : personnes consolidées (dispo, crédits) + quotas + cible CHEF.
- `03_schedule_chef.json` : planning vide avec les gardes CHEF.
- `04_schedule.json` : planning complet + cibles par personne + comptages.
- `05_planning.json` : `weeks` (L1/L2 avec personne, groupe, %), `by_person`,
  `stats`, `validation` (`ok`, `errors`, `notes`).
- `06_credits.json` : crédits par personne (L1/L2 et fériés L1/L2), historique
  CHEF, résumé, `under_target`, `below_target_round`, avertissements.
- `rapport.txt` : rapport lisible du round, en texte brut.
- `planning.csv` : planning pour Excel (UTF-8 BOM, séparateur `;`).

---

## Limites connues (assumées pour ce prototype)

- L'exe Windows n'est **pas signé** : SmartScreen peut afficher un
  avertissement au premier lancement.
- Les disponibilités sont des **semaines**, pas des jours.
- En mode Excel, les fériés sont **déclarés à la main** (`Férié ?`) : c'est la
  secrétaire qui décide, pas de calendrier. En mode JSON, la liste par défaut est
  « suisse » (1er janvier, Vendredi-Saint, Lundi de Pâques, Ascension, Lundi de
  Pentecôte, 1er août, Noël), éditable par période.
- La 2e ligne est toujours pourvue (pas de notion « 2e ligne désactivée »).
- Une personne ne peut pas faire L1 et L2 la même semaine (max 1 garde/semaine).
- La répartition est un **glouton** déterministe, pas un solveur global : les
  crédits résiduels de fin de fichier sont de l'ordre de ±0,75 garde et sont
  repris au fichier suivant. Les fériés sont traités à part, en pré-affectation.
- **Chaque semaine a au moins un HOPA** (paramètre `min_one_hopa_per_week`) :
  aucune semaine à 2 HOPB. En revanche, avec 35 créneaux HOPA pour 26 semaines,
  une partie des semaines a forcément 2 HOPA (54 sur 156 dans la démo) ; c'est
  la contrepartie arithmétique du 67/33, pas un bug.
- Si aucune personne HOPA n'est disponible une semaine donnée, la contrainte est
  impossible : la semaine reste à 2 HOPB, avec un avertissement et une erreur de
  validation dans `05_planning.json`.

Toutes les interprétations et les endroits où les changer sont documentés dans
[`rapport_decisions.md`](rapport_decisions.md).


---

## Licence

MIT — voir [`LICENSE`](LICENSE).
