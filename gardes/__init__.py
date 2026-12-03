"""Backbone du prototype de répartition des gardes de Radiologie Interventionnelle.

Pipeline en 6 étapes, chacune lit des JSON et écrit un JSON:

  p1_period    -> semaines ISO, jours fériés
  p2_people    -> personnes, disponibilités, crédits, quotas HOPA/HOPB, cible CHEF
  p3_chef        -> placement du chef de service (CHEF) en premier
  p4_assign    -> répartition des autres gardes (L1 puis L2)
  p5_planning  -> planning final "qui fait quelle semaine"
  p6_credits   -> crédits de garde + rapport

Aucune dépendance externe (stdlib uniquement).
"""

__version__ = "1.6.0"

LINE1 = "L1"
LINE2 = "L2"
LINES = (LINE1, LINE2)
GROUPS = ("HOPA", "HOPB")
