# cmdnav

Navigateur de commandes en terminal, dans l'esprit de [ranger](https://github.com/ranger/ranger) :
une interface ncurses à trois panneaux qui parcourt les commandes usuelles du système au lieu des fichiers.

- **panneau de gauche** : les catégories (`fichiers`, `texte`, `réseau`, `processus`, `disque`, `utilisateurs`, `paquets`, …) ;
- **panneau central** : `catégorie | commande | description`, trié et regroupé par catégorie ;
- **panneau de droite** : aperçu détaillé de la commande sélectionnée (type, emplacement, page man, extrait du code source).

## Installation

Aucune dépendance autre que Python 3.10+ et un terminal compatible ncurses.

```sh
pip install -e .      # installe la commande `cmdnav`
```

Sans installation :

```sh
./bin/cmdnav          # ou : python3 -m cmdnav
python3 -m cmdnav --list   # liste non interactive, format TSV
```

## Utilisation

```sh
cmdnav
cmdnav --no-aliases                      # ignore les alias/fonctions du shell
cmdnav --config ~/.config/mes-commandes.json
```

### Touches

| Touche | Action |
| --- | --- |
| `j` / `↓`, `k` / `↑` | commande suivante / précédente |
| `h` / `←` | début de la catégorie courante, puis catégorie précédente |
| `l` / `→`, `n` / `N` | catégorie suivante / précédente |
| `g` / `Home`, `G` / `End` | première / dernière commande |
| `PgUp` / `PgDn` | page précédente / suivante |
| `/` | filtre live sur le nom, la catégorie et la description (accents ignorés) |
| `Entrée` (valide le filtre), `Échap` (annule), `c` | gestion du filtre |
| `Entrée` / `m` | page man complète (`man <commande>`), dans le pager du terminal |
| `s` | source de la commande : script, alias ou fonction shell (`which` + lecture du fichier) |
| `p` / `v` | aperçu en plein écran, défilable |
| `?` | aide |
| `q` / `Échap` | quitter |

Dans les visionneuses : `j/k`, `PgUp/PgDn`, `g/G`, `q` ou `Échap`.

La touche `s` affiche le contenu du script quand `which <commande>` pointe vers un fichier texte
(exécutable shell, Python, Perl…), la définition d'un alias ou le corps d'une fonction shell.
Pour les binaires, l'outil indique le chemin et le type renvoyé par `file`. La touche `Entrée`
lance le vrai `man <commande>` : si `man` n'est pas installé, un message est affiché au lieu
de quitter l'interface.

## Ajouter ses propres commandes

Deux fichiers sont lus automatiquement dans `~/.config/cmdnav` (ou `$XDG_CONFIG_HOME/cmdnav`) :

**`commands.json`** — une liste, ou un objet avec `commands`, `include_aliases` et `shell_files` :

```json
{
  "include_aliases": true,
  "commands": [
    {
      "category": "perso",
      "name": "mon-deploy",
      "description": "Déployer le projet courant"
    },
    {
      "category": "devops",
      "name": "kubectl",
      "description": "Piloter un cluster Kubernetes"
    }
  ]
}
```

**`commands.txt`** — une ligne par commande, `catégorie|nom|description` :

```
# catégorie|commande|description
perso|mon-backup|Sauvegarder mes documents
devops|terraform|Gérer l'infrastructure
```

Une entrée personnelle qui porte le même nom qu'une commande fournie la remplace, ce qui
permet de changer sa catégorie ou sa description.

Alias et fonctions shell sont détectés dans `~/.bashrc`, `~/.bash_aliases`, `~/.zshrc`,
`~/.profile` et `~/.config/cmdnav/shellrc` (ou `$XDG_CONFIG_HOME/cmdnav/shellrc`). Ils apparaissent dans les catégories `alias` et
`fonctions`, et la touche `s` montre leur définition avec son fichier d'origine. Le champ
`shell_files` permet de remplacer cette liste ; `include_aliases: false` (ou
`--no-aliases`) désactive complètement la détection.

## Structure

```
cmdnav/
├── __init__.py
├── __main__.py       # CLI (--list, --config, --no-aliases)
├── commands.json     # base fournie avec l'outil
├── data.py           # chargement base, config, alias et fonctions
├── resolver.py       # which/type/man/source
└── ui.py             # interface ncurses et visionneuses
bin/cmdnav            # lanceur direct
tests/                # tests unitaires
```

## Tests

```sh
python3 -m unittest discover -s tests -v
```
