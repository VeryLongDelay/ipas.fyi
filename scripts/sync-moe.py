#!/usr/bin/env python3
"""Merge MountainofPenguin/moe-altstore's maintained catalog into repo.json."""

import json
import pathlib
import urllib.request


MOE_SOURCE_URL = "https://raw.githubusercontent.com/MountainofPenguin/moe-altstore/main/apps.json"
MOE_RELEASE_PREFIX = "https://github.com/MountainofPenguin/moe-altstore/releases/download/"


def get_json(url):
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "ipas-fyi-moe-sync"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def is_moe_app(app):
    return any(
        version.get("downloadURL", "").startswith(MOE_RELEASE_PREFIX)
        for version in app.get("versions", [])
    )


def validate_apps(apps):
    if not isinstance(apps, list) or not apps:
        raise RuntimeError("Moe source did not provide a non-empty apps array")

    required = ("name", "bundleIdentifier", "developerName", "iconURL", "versions")
    for index, app in enumerate(apps):
        if not isinstance(app, dict) or any(not app.get(field) for field in required):
            raise RuntimeError(f"Moe source app at index {index} is missing required fields")
        if not isinstance(app["versions"], list) or not app["versions"]:
            raise RuntimeError(f"Moe source app at index {index} has no versions")
        if any(not version.get("downloadURL") for version in app["versions"]):
            raise RuntimeError(f"Moe source app at index {index} has a version without downloadURL")


def main():
    source = get_json(MOE_SOURCE_URL)
    moe_apps = source.get("apps")
    validate_apps(moe_apps)

    repo_path = pathlib.Path("repo.json")
    repo = json.loads(repo_path.read_text(encoding="utf-8"))
    existing_apps = repo.get("apps", [])
    retained_apps = [app for app in existing_apps if not is_moe_app(app)]
    repo["apps"] = retained_apps + moe_apps
    repo_path.write_text(json.dumps(repo, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    reddit_apps = [app for app in moe_apps if "reddit" in app.get("name", "").casefold()]
    reddit_versions = sum(len(app["versions"]) for app in reddit_apps)
    print(
        f"Merged {len(moe_apps)} Moe apps, including {len(reddit_apps)} Reddit listings "
        f"with {reddit_versions} versions, into repo.json"
    )


if __name__ == "__main__":
    main()
