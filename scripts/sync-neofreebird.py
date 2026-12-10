#!/usr/bin/env python3
"""Mirror NeoFreeBird's sideloaded IPAs into this repository's GitHub Releases."""

import datetime as dt
import json
import os
import pathlib
import subprocess
import tempfile
import urllib.request
import zipfile


UPSTREAM = "NeoFreeBird/app"
TARGET = os.environ["GITHUB_REPOSITORY"]
TARGET_SHA = os.environ["GITHUB_SHA"]
API = f"https://api.github.com/repos/{UPSTREAM}/releases?per_page=100"
APPS = (
    ("sideloaded-x.ipa", "Sideloaded X", "Sideloaded X for iOS"),
    ("sideloaded-twitter.ipa", "Sideloaded Twitter", "Sideloaded Twitter for iOS"),
)


def get_json(url):
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "ipas-fyi-release-sync"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def select_asset(releases, expected_name):
    asset_name_fragment = expected_name.casefold().removesuffix(".ipa")
    for release in releases:
        if release.get("draft") or release.get("prerelease"):
            continue
        for asset in release.get("assets", []):
            asset_name = asset["name"].casefold()
            if asset_name_fragment in asset_name and asset_name.endswith(".ipa"):
                return release, asset
    raise RuntimeError(f"No published release contains {expected_name}")


def download(url, destination):
    request = urllib.request.Request(url, headers={"User-Agent": "ipas-fyi-release-sync"})
    with urllib.request.urlopen(request, timeout=300) as response, destination.open("wb") as output:
        while chunk := response.read(1024 * 1024):
            output.write(chunk)


def ipa_metadata(path):
    with zipfile.ZipFile(path) as ipa:
        info_path = next(
            name for name in ipa.namelist()
            if name.startswith("Payload/") and name.endswith(".app/Info.plist")
        )
        import plistlib

        info = plistlib.loads(ipa.read(info_path))
    version = str(info.get("CFBundleShortVersionString") or info["CFBundleVersion"])
    return info["CFBundleIdentifier"], version


def gh(*args):
    subprocess.run(["gh", *args], check=True)


def main():
    releases = get_json(API)
    selected = [(name, title, description, *select_asset(releases, name)) for name, title, description in APPS]
    selected_release_tags = list(dict.fromkeys(
        release["tag_name"] for _, _, _, release, _ in selected
    ))

    repo_path = pathlib.Path("repo.json")
    repo = json.loads(repo_path.read_text())
    repo.pop("identifier", None)
    repo.setdefault("subtitle", "Sideloaded apps from ipas.fyi")
    repo.setdefault("description", "A source for mirrored iOS apps.")
    repo.setdefault("iconURL", "https://ipas.fyi/favicon.ico")
    repo.setdefault("website", "https://ipas.fyi")
    repo.setdefault("patreonURL", "")
    repo.setdefault("tintColor", "#6b5bff")
    new_apps = []

    with tempfile.TemporaryDirectory(prefix="ipas-fyi-") as temp_dir:
        temp_path = pathlib.Path(temp_dir)
        downloaded = []
        app_versions = []
        for filename, title, description, release, asset in selected:
            ipa_path = temp_path / filename
            download(asset["browser_download_url"], ipa_path)
            bundle_id, version = ipa_metadata(ipa_path)
            app_versions.append((title, version))
            published = dt.datetime.fromisoformat(release["published_at"].replace("Z", "+00:00"))
            version_date = published.date().isoformat()
            new_apps.append({
                "name": title,
                "bundleIdentifier": bundle_id,
                "developerName": "NeoFreeBird",
                "subtitle": f"{title} · NFB {release['tag_name']} · {title.removeprefix('Sideloaded ')} {version}",
                "localizedDescription": f"{description}. NeoFreeBird release {release['tag_name']}; {title.removeprefix('Sideloaded ')} version {version}.",
                "version": version,
                "versionDate": version_date,
                "size": asset["size"],
                "versions": [{
                    "version": version,
                    "date": published.isoformat().replace("+00:00", "Z"),
                    "size": asset["size"],
                    "downloadURL": asset["browser_download_url"],
                }],
            })
            downloaded.append(ipa_path)

        nfb_versions = "-".join(selected_release_tags)
        twitter_x_versions = "-".join(f"{title.removeprefix('Sideloaded ')}-{version}" for title, version in app_versions)
        release_tag = f"neofreebird-{nfb_versions}-apps-{twitter_x_versions}"
        release_url = f"https://github.com/{TARGET}/releases/download/{release_tag}"
        for entry, (filename, _, _, _, _) in zip(new_apps, selected, strict=True):
            download_url = f"{release_url}/{filename}"
            entry["downloadURL"] = download_url
            entry["versions"][0]["downloadURL"] = download_url

        latest_release = max(
            (release for _, _, _, release, _ in selected),
            key=lambda release: release["published_at"],
        )
        if output_path := os.environ.get("GITHUB_OUTPUT"):
            with open(output_path, "a", encoding="utf-8") as output:
                output.write(f"latest_release_tag={latest_release['tag_name']}\n")

        existing = subprocess.run(
            ["gh", "release", "view", release_tag, "--repo", TARGET],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode == 0
        if not existing:
            version_summary = "; ".join(
                f"{title}: NFB {release['tag_name']}, app {version}"
                for (title, version), (_, _, _, release, _) in zip(app_versions, selected, strict=True)
            )
            notes = f"Mirrored from https://github.com/NeoFreeBird/app/releases.\n\n{version_summary}"
            gh("release", "create", release_tag, "--repo", TARGET, "--target", TARGET_SHA,
               "--title", "NeoFreeBird " + " / ".join(
                   f"{release['tag_name']} ({title} {version})"
                   for (title, version), (_, _, _, release, _) in zip(app_versions, selected, strict=True)
               ),
               "--notes", notes, *(str(path) for path in downloaded))

    repo["apps"] = new_apps
    repo_path.write_text(json.dumps(repo, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
