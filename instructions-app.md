## Concept

- Une app lightweight python avec .exe pour la repartition des gardes de Radiologie Interventionelle (RI)
- 2 groupes (HOPA et HOPB) se partagent des semaines de garde, chaque semaine contient 1 premiere ligne (le plus important) et 1 deuxieme ligne (moins important car pas toujours activé), donc 2 personnes sur le planning pour tout une semaine, qui changent chaque semaine.
- HOPA couvre 67% des slots et HOPB 33%
- Chaque planning couvre une periode d’un certain nombre de semaines
- besoin de 5 inputs
  - les semaines concernées à attribuer (chacun sera 1 tab d’un fichier excel)
  - nombre de personne par groupe (HOPAa, HOPAb, etc. ; HOPBa, HOPBb etc.) et pourcentage de travail de chaque personne (généralement 80% ou 100%)
  - disponibilités des personnes (semaines ou ils se déclarent indisponibles)
  - credits des gardes en exces pour certains lors du round précédent
  - jours de disponibilité du chef de service (CHEF), lui c’est special il dicte ses disponibilités et il fait entre 0 et 20% max en pourcentage de travail, il est le premier de tout le monde a poser les gardes, si possible on lui donne les 20% des le debut sinon le max selon ses dispo, et on le crédite pas. faire moit-moit entre 1ere ligne et 2e ligne. 
- Le but est de prendre les input et de remplir le planning de 1e et 2e lignes en faisant en sorte quil y ait en priorité
  - 1. un nombre egal de semaine de 1er ligne entre les personnes, en respectant la contrainte hopb-hopa
    2. un nombre egal de 2e ligne (un peu moins important)
- Les gens qui font moins de garde que les autres il faut les rapporter, et il faut pouvoir les entrer lors du prochain round pour que ca soit pris en compte
- Les credits comptent les gardes fait en trop, et il faut aussi les credits des gardes en lors de jours feriés à compter pour que au prochain round ce ne soint pas les memes qui soient mis sur des jours feriés.



## App Proof of concept

- Il faut une app qui prenne les 5 inptus sous forme de fichier json deja, sans s’occuper du excel qu’il y aura au final
- Prendre ces parametres pour le proof
  - HOPAa: 80%
  - HOPAb: 100%
  - HOPAc: 80%
  - HOPAd: 100%
  - HOPAe: 100%
  - HOPAchef: Special (entre 0-20% selon description sans creditage)
  - HOPBa: 80%
  - HOPBb: 80%
  - HOPBc: 80%
- Ne pas mettre de credit au debut
- Prevoir les 6 premiers mois de 2027 , puis créer aussi les json des 6 prochains2027 , 6 prochains 2028 et 6 prochains 2028 et 6 2029 et 6 2029, pour quon puisse tester une apres l’autre les distributions en prenant en compte les credits qui vont s’accumuler et s’équiliber sur 3 ans et 6 rounds.
- L’app doit donc faire le pipeline suivant en multiples pipelines qui s’enchainent et sont individuellement editables
  - determiner la periode a traiter (pipeline 1)
  - determiner qui sont les gens de chaque hopital et leur pourcentage et leur credit et leur indisponibilités (pipeline 2)
  - determiner CHEF et commencer a remplir le programme vide avec ses contraintes (pipeline 3)
  - determiner la repartition des autres semaines
  - faire un json output de qui fait chaque semaine
  - faire un json output des credits de garde.