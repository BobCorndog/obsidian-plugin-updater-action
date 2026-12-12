# What this is
This is a GitHub Actions workflow that automatically updates all plugins and themes in an [Obsidian](https://obsidian.md) vault that is in a git repository. This automatically pulls releases from GitHub sources WITHOUT review. However, it only installs releases that are at least 48 hours old. If you want to change this, change it on line 12 of the python file.

# Setup
Put `update-plugins.yaml` into `.github/workflows/`
Put `update-obsidian-plugins.py` into `.github/scripts`. If you want to change this, it's on line 34 of the YAML file.

Make sure this workflow has read and write permissions. This is under Settings>Actions>General>Workflow permissions.

If a branch requires pull requests and reviews, this cannot directly push.

# When this runs
This runs by default at 3:15 New York time. This may be late because GitHub delays scheduled runs. Change this on lines 5 and 6 of the YAML file. This will not commit if there are no changes.

# Pin packages
If you don't want some packages to be updated, put their names or IDs (ID is only for plugins) into the `pinList` set on line 13 of the python file.

# Commit messages
By default this uses [Conventional Commits](https://www.conventionalcommits.org/). A standard commit may look like this:

```
chore(plugins): update plugins plugin-name-1, plugin-name-2, and plugin-name-3, plus themes theme-name-1 and theme-name-2

Plugins:
- plugin-name-1: 1.0.0 -> 2.0.0
- plugin-name-2: 1.0.0 -> 1.1.0
- plugin-name-3: 1.0.0 -> 1.0.1

Themes:
- theme-name-1: 1.0.0 -> 2.0.0
- theme-name-2: 1.0.0 -> 2.0.0
```

If there are no themes or plugins, those sections will just be skipped. If you want to change it, the commit message is constructed on lines 260-295 in the python file. The choice to use name or id for plugins is on line 10 of the python file.

# Disable plugin and/or theme updating
To disable automatic plugin updating, change `True` on line 14 of the python script to `False`. For themes, change the one on line 15.

# Other stuff
This assumes that your `.obsidian/` directory is in repository root. If that is not the case, change `extensionsRoot` on line 11 to your actual path.