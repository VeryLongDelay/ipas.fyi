#!/usr/bin/env python3
"""Mirror NeoFreeBird's sideloaded IPAs into this repository's GitHub Releases."""

import datetime as dt
import json
import os
import pathlib
import plistlib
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
        info = plistlib.loads(ipa.read(info_path))
    version = str(info.get("CFBundleShortVersionString") or info["CFBundleVersion"])
    return info["CFBundleIdentifier"], version


def extract_app_icon(path, destination):
    """Extract the largest PNG app icon referenced by the IPA's Info.plist."""
    with zipfile.ZipFile(path) as ipa:
        app_info_path = next(
            name for name in ipa.namelist()
            if name.startswith("Payload/") and name.endswith(".app/Info.plist")
        )
        info = plistlib.loads(ipa.read(app_info_path))
        app_prefix = app_info_path.removesuffix("Info.plist")
        declared_names = []
        icons = info.get("CFBundleIcons", {}).get("CFBundlePrimaryIcon", {})
        declared_names.extend(icons.get("CFBundleIconFiles", []))
        declared_names.extend(info.get("CFBundleIconFiles", []))

        candidates = []
        for item in ipa.infolist():
            name = item.filename
            if not name.startswith(app_prefix) or not name.lower().endswith(".png"):
                continue
            basename = pathlib.PurePosixPath(name).name
            stem = basename.removesuffix(".png")
            declared = any(stem == icon or stem.startswith(f"{icon}@") for icon in declared_names)
            data = ipa.read(item)
            if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
                continue
            width = int.from_bytes(data[16:20], "big")
            height = int.from_bytes(data[20:24], "big")
            # Prefer the app icon declared in Info.plist, while retaining a fallback
            # for packages that only include an asset catalog's loose PNGs.
            score = (int(declared), width * height)
            candidates.append((score, data))

        if not candidates:
            raise RuntimeError(f"No PNG app icon found in {path.name}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(max(candidates, key=lambda candidate: candidate[0])[1])


def make_twitter_duplicate(source, destination):
    """Copy the Twitter IPA, rename its app bundle, and change its bundle ID."""
    with zipfile.ZipFile(source) as original:
        app_prefix = next(
            name.removesuffix("Info.plist")
            for name in original.namelist()
            if name.startswith("Payload/") and name.endswith(".app/Info.plist")
        )
        app_name = app_prefix.removeprefix("Payload/").removesuffix("/")
        duplicate_name = app_name.removesuffix(".app") + "-duplicate.app"
        duplicate_prefix = f"Payload/{duplicate_name}/"
        with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as duplicate:
            for item in original.infolist():
                renamed = item.filename.replace(app_prefix, duplicate_prefix, 1) if item.filename.startswith(app_prefix) else item.filename
                contents = original.read(item.filename)
                if item.filename == f"{app_prefix}Info.plist":
                    info = plistlib.loads(contents)
                    info["CFBundleIdentifier"] = "com.atebits.tweetie"
                    contents = plistlib.dumps(info, fmt=plistlib.FMT_XML, sort_keys=False)
                duplicate.writestr(renamed, contents)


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
    repo.setdefault("identifier", "fyi.ipas.repo")
    repo.setdefault("subtitle", "Sideloaded apps from ipas.fyi")
    repo.setdefault("description", "A source for mirrored iOS apps.")
    icon_base_url = f"https://raw.githubusercontent.com/{TARGET}/main/icons"
    repo["iconURL"] = f"{icon_base_url}/source.png"
    repo.setdefault("website", "https://ipas.fyi")
    repo.setdefault("patreonURL", "")
    repo.setdefault("tintColor", "#6b5bff")
    new_apps = []

    with tempfile.TemporaryDirectory(prefix="ipas-fyi-") as temp_dir:
        temp_path = pathlib.Path(temp_dir)
        downloaded = []
        app_versions = []
        mirrored_filenames = []
        icon_urls = {}
        for filename, title, description, release, asset in selected:
            source_path = temp_path / filename
            download(asset["browser_download_url"], source_path)
            bundle_id, version = ipa_metadata(source_path)
            icon_filename = filename.removesuffix(".ipa") + ".png"
            extract_app_icon(source_path, pathlib.Path("icons") / icon_filename)
            icon_urls[title] = f"{icon_base_url}/{icon_filename}"
            safe_nfb_version = release["tag_name"].removeprefix("v")
            safe_app_version = version.replace("/", "-")
            mirrored_filename = f"{filename.removesuffix('.ipa')}-nfb-{safe_nfb_version}-app-{safe_app_version}.ipa"
            ipa_path = temp_path / mirrored_filename
            source_path.replace(ipa_path)
            mirrored_filenames.append(mirrored_filename)
            app_versions.append((title, version))
            published = dt.datetime.fromisoformat(release["published_at"].replace("Z", "+00:00"))
            version_date = published.date().isoformat()
            new_apps.append({
                "name": title,
                "bundleIdentifier": bundle_id,
                "developerName": "NeoFreeBird",
                "iconURL": icon_urls[title],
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

            if title == "Sideloaded Twitter":
                duplicate_filename = f"sideloaded-twitter-duplicate-nfb-{safe_nfb_version}-app-{safe_app_version}.ipa"
                duplicate_path = temp_path / duplicate_filename
                make_twitter_duplicate(ipa_path, duplicate_path)
                duplicate_bundle_id, duplicate_version = ipa_metadata(duplicate_path)
                if duplicate_bundle_id != "com.atebits.tweetie":
                    raise RuntimeError(f"Duplicate IPA has unexpected bundle ID {duplicate_bundle_id}")
                duplicate_title = "Sideloaded Twitter Duplicate"
                new_apps.append({
                    "name": duplicate_title,
                    "bundleIdentifier": duplicate_bundle_id,
                    "developerName": "NeoFreeBird",
                    "iconURL": icon_urls[title],
                    "subtitle": f"{duplicate_title} · NFB {release['tag_name']} · Twitter {duplicate_version}",
                    "localizedDescription": f"{description}, with bundle identifier {duplicate_bundle_id}. NeoFreeBird release {release['tag_name']}; Twitter version {duplicate_version}.",
                    "version": duplicate_version,
                    "versionDate": version_date,
                    "size": duplicate_path.stat().st_size,
                    "versions": [{
                        "version": duplicate_version,
                        "date": published.isoformat().replace("+00:00", "Z"),
                        "size": duplicate_path.stat().st_size,
                        "downloadURL": "",
                    }],
                })
                downloaded.append(duplicate_path)
                mirrored_filenames.append(duplicate_filename)

        nfb_versions = "-".join(selected_release_tags)
        twitter_x_versions = "-".join(f"{title.removeprefix('Sideloaded ')}-{version}" for title, version in app_versions)
        release_tag = f"neofreebird-{nfb_versions}-apps-{twitter_x_versions}-twitter-duplicate"
        release_url = f"https://github.com/{TARGET}/releases/download/{release_tag}"
        for entry, filename in zip(new_apps, mirrored_filenames, strict=True):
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
