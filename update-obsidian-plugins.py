import base64
from datetime import datetime, timezone
import json
import os
import requests
import sys

# Settings here
settings = {
    "commitBodyFormatting": "name", # This should be either "id" or "name". If you want you can do versionOld or versionNew, but that doesn't make sense. This will change what format the body of the commit displays in.
    "extensionsRoot": ".obsidian", # This is where your plugins/ and themes/ folders are stored. If they are not under /.obsidian/, then put the path here.
    "minReleaseAgeHours": 48, # Only installs releases at least this many hours old. Set to 0 to ignore this.
    "pinList": set(), # These are plugins/themes that you do not want automatically updated. Put the names or ids (only for plugins) in here.
    "pluginsActive": True, # Changing this to False will disable updating plugins
    "themesActive": True # Changing this to False will disable updating themes.
}

# Only take the actual files
wantedFiles = {
    "plugins": {"main.js", "manifest.json", "styles.css"},
    "themes": {"theme.css", "manifest.json"},
}

kinds = []

if settings["pluginsActive"]:
    kinds.append("plugins")
if settings["themesActive"]:
    kinds.append("themes")
if not kinds:
    sys.exit(0) # Everything is disabled, so end successfully

installed = {}
for kind in kinds:
    path = os.path.join(settings["extensionsRoot"], kind)

    if not os.path.isdir(path):
        print(f"::warning::No {kind} folder found at {path}. If you have {kind} installed, your extensionsRoot variable likely needs to be changed.")
        installed[kind] = set()
        continue

    installed[kind] = {entry.name for entry in os.scandir(path) if entry.is_dir()}

def fetchCommunityList(kind, url): # Returns the list, or None if download failed
    try:
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, ValueError) as error:
        print(f"::warning::Couldn't download the community {kind} list, so {kind} won't be updated this run: {error}")
        return None

communityURLs = {
    "plugins": "https://raw.githubusercontent.com/obsidianmd/obsidian-releases/refs/heads/master/community-plugins.json",
    "themes": "https://raw.githubusercontent.com/obsidianmd/obsidian-releases/refs/heads/master/community-css-themes.json",
}

communityLists = {}
for kind in kinds:
    communityLists[kind] = fetchCommunityList(kind, communityURLs[kind])

if all(communityLists[kind] is None for kind in kinds): # All lists failed
    print("::error::Failure to download lists, so update nothing")
    sys.exit(1)

# Check Obsidian's removed lists to see if any are installed
removedURLs = {
    "plugins": ("https://raw.githubusercontent.com/obsidianmd/obsidian-releases/refs/heads/master/community-plugins-removed.json", "id"),
    "themes": ("https://raw.githubusercontent.com/obsidianmd/obsidian-releases/refs/heads/master/community-css-themes-removed.json", "name"),
}

for kind in kinds:
    if not installed[kind]:
        continue # No plugins or themes installed, so don't download

    url, key = removedURLs[kind]
    try:
        removedResponse = requests.get(url, timeout=30)
        removedResponse.raise_for_status()
        removedList = removedResponse.json()
    except (requests.RequestException, ValueError) as error:
        print(f"::warning::Couldn't check for removed {kind}: {error}") # Not fatal, updates can still go ahead
        continue

    for removed in removedList:
        if removed.get(key) in installed[kind]:
            message = f"{kind[:-1].capitalize()} {removed.get('name', removed.get(key))} was removed from Obsidian's community directory: {removed.get('reason', 'no reason given')}. You may want to uninstall it."
            if removed.get("issue"):
                message += f" Details: {removed['issue']}"
            print(f"::warning::{message}")

toUpdate = {}
for kind in kinds:
    toUpdate[kind] = []
    for entry in communityLists[kind] or []: # "or []" incase download failed
        entry.setdefault("id", entry["name"]) # Themes are named after their name since they lack an id
        if entry["id"] not in installed[kind]:
            continue
        if entry["id"] in settings["pinList"] or entry["name"] in settings["pinList"]:
            continue
        toUpdate[kind].append(entry)

def githubHeaders(): # Headers for GitHub API requests + token (if it exists)
    headers = {"Accept": "application/vnd.github+json"}
    token = os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers

def fetchManifest(repo): # Downloads the repo manifest
    headers = githubHeaders()

    response = requests.get(f"https://api.github.com/repos/{repo}/contents/manifest.json", headers=headers, timeout=30)
    if response.status_code == 404:
        print(f"::warning::{repo} has no manifest.json, falling back to its latest release")
        return None, None
    response.raise_for_status()

    responseFile = response.json()
    if responseFile.get("type") != "file":
        return None, None

    content = base64.b64decode(responseFile["content"]).decode("utf-8")
    contentDict = json.loads(content)

    return contentDict.get("version"), contentDict.get("name")

def downloadRelease(repo, destination, tag, kind): # Returns old version. Changes the files
    versionNew = None # If tag is not None, then this will be returned at the end unmodified.

    apiURL = f"https://api.github.com/repos/{repo}/releases/tags/{tag}"

    if tag is None:
        apiURL = f"https://api.github.com/repos/{repo}/releases/latest"

    headers = githubHeaders()

    response = requests.get(apiURL, headers=headers, timeout=30)
    if response.status_code == 404 and tag is not None:
        # If releases are tagged v1.2.3 instead of 1.2.3 fall back to latest release
        tag = None
        response = requests.get(f"https://api.github.com/repos/{repo}/releases/latest", headers=headers, timeout=30)
    if response.status_code == 404:
        print(f"::warning::{repo} has no GitHub release, skipping")
        return None, None
    response.raise_for_status()

    release = response.json()

    if tag is None:
        versionNew = release.get("tag_name") # Incase fetchManifest() failed, returns latest release.

    try:
        with open(os.path.join(destination, "manifest.json")) as manifest:
            manifestDict = json.load(manifest)
            versionOld = manifestDict["version"]
    except FileNotFoundError: # Some themes don't have a manifest.json
        versionOld = "unknown"

    if versionOld == (tag or versionNew or "").removeprefix("v"):
        return None, None

    # Wait until the release is old enough. For the default, 48, Obsidian's review would have run
    published = release.get("published_at")
    if published and settings["minReleaseAgeHours"]:
        age = datetime.now(timezone.utc) - datetime.fromisoformat(published.replace("Z", "+00:00"))
        ageHours = age.total_seconds() / 3600
        if ageHours < settings["minReleaseAgeHours"]:
            print(f"Waiting on {repo} {release.get('tag_name')}: released {ageHours:.0f} hours ago, will install once it's {settings['minReleaseAgeHours']} hours old")
            return None, None

    assets = release.get("assets", [])
    mainFile = "main.js" if kind == "plugins" else "theme.css"
    if mainFile not in {os.path.basename(asset["name"]) for asset in assets}:
        print(f"::warning::{repo} release {release.get('tag_name')} has no {mainFile}, skipping") # Missing important files, so skip
        return None, None

    files = {} # Dictionary where files get written to until everything is done downloading

    for asset in assets:
        filename = os.path.basename(asset["name"])
        if filename not in wantedFiles[kind]:
            continue # Skip extra files if they were put in there for some reason
        assetHeaders = {**headers, "Accept": "application/octet-stream"}

        download = requests.get(asset["url"], headers=assetHeaders, timeout=60)
        download.raise_for_status()
        files[filename] = download.content

    if not files.get(mainFile, b"").strip():
        print(f"::warning::{repo} release {release.get('tag_name')} has an empty {mainFile}, skipping") # main.js or theme.css is empty
        return None, None

    if "manifest.json" in files:
        try:
            json.loads(files["manifest.json"])
        except ValueError:
            print(f"::warning::{repo} release {release.get('tag_name')} has a broken manifest.json, skipping") # manifest.json is empty
            return None, None

    
    os.makedirs(destination, exist_ok=True) # Everything is validish, move on to writing
    for filename, content in files.items():
        with open(os.path.join(destination, filename), "wb") as output:
            output.write(content) # if it fails while writing there's probably bigger issues

    return versionOld, versionNew

def returnEntry(pluginDict, kind): # "plugins" or "themes"
    versionNew, pluginName = fetchManifest(pluginDict["repo"])

    if pluginName is None:
        pluginName = pluginDict["name"] # If above fails, use obsidian community list name

    versionOld, versionNew2 = downloadRelease(pluginDict["repo"], os.path.join(settings["extensionsRoot"], kind, pluginDict["id"]), versionNew, kind)

    if versionOld is None:
        return None # Already up to date, or no release found

    if versionNew is None:
        versionNew = versionNew2
    if versionNew is None:
        versionNew = "Error finding new version"
        print(f"::warning::Updated {kind[:-1]} {pluginDict['id']} but new version number couldn't be found")

    versionNew = versionNew.removeprefix("v")
    print(f"::notice::Updated {kind[:-1]} {pluginName}: {versionOld} -> {versionNew}")

    return {
        "name": pluginName, # This is so commitBodyFormatting can work 
        "id": pluginDict["id"],
        "versionOld": versionOld,
        "versionNew": versionNew
    }

def safeReturnEntry(pluginDict, kind): # Do only a warning for a specific plugin/theme so everything else can still go on
    try:
        return returnEntry(pluginDict, kind)
    except requests.HTTPError as error:
        # 401/403/429 mean bad token or rate limiting so fail
        if error.response is not None and error.response.status_code in (401, 403, 429):
            raise
        print(f"::warning::Skipping {kind[:-1]} {pluginDict['id']}: {error}")
    except (requests.RequestException, ValueError) as error: # Network problems or broken JSON in repo
        print(f"::warning::Skipping {kind[:-1]} {pluginDict['id']}: {error}")
    return None

updated = {"plugins": {}, "themes": {}}

for kind in kinds:
    for entry in toUpdate[kind]:
        result = safeReturnEntry(entry, kind)
        if result is not None:
            updated[kind][result["name"]] = result

if not (updated["plugins"] or updated["themes"]):
    print("Nothing to update")
    sys.exit(0)

# Construct commit message
newPluginDict = dict(sorted(updated["plugins"].items()))
newThemeDict = dict(sorted(updated["themes"].items()))

def joinNames(names): # Forms the commit message which gets passed to pluralize()
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} and {names[1]}"
    return ", ".join(names[:-1]) + f", and {names[-1]}"

def pluralize(word, dictionary): # If there's multiple entries, add an s. Like plugin to plugins. Also then adds the names to the end
    names = list(dictionary)
    if len(names) > 1:
        word += "s"
    return f"{word} {joinNames(names)}"

def bodySection(title, dictionary): # Formats all the commit body stuff
    lines = [f"{title}:"]
    for entry in dictionary.values():
        lines.append(f"- {entry[settings['commitBodyFormatting']]}: {entry['versionOld']} -> {entry['versionNew']}")
    return "\n".join(lines)

subjectParts = []
bodyParts = []

if newPluginDict:
    subjectParts.append(pluralize("plugin", newPluginDict))
    bodyParts.append(bodySection("Plugins", newPluginDict))

if newThemeDict:
    subjectParts.append(pluralize("theme", newThemeDict))
    bodyParts.append(bodySection("Themes", newThemeDict))

commit_message = "chore(plugins): update " + ", plus ".join(subjectParts)
commit_body = "\n\n".join(bodyParts)

# Send commit messages out to the workflow
with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
    output.write(f"commit_subject={commit_message}\n")
    output.write(f"commit_body<<COMMIT_BODY_EOF\n{commit_body}\nCOMMIT_BODY_EOF\n") # Body is a multiline value