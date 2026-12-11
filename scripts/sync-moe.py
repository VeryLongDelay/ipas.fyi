#!/usr/bin/env python3
"""Download Moe IPAs from its source site and mirror them in this repo's releases.

The scraper and download pipeline are adapted from MountainofPenguin/moe-altstore
(MIT licensed). Unlike the upstream catalog importer, this script obtains each
IPA directly from Moe's site and hosts it under this repository's GitHub Releases.
"""

from __future__ import annotations

import datetime as dt
from html.parser import HTMLParser
import hashlib
import json
import os
import pathlib
import plistlib
import re
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass

BASE_URL = "https://moe.mohkg1017.pro"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.0 Safari/605.1.15"
)
PAGE_COUNT = 11
PAGE_DELAY_SECONDS = 1.5
TARGET = os.environ["GITHUB_REPOSITORY"]
TARGET_SHA = os.environ["GITHUB_SHA"]
MOE_RELEASE_PREFIX = f"https://github.com/{TARGET}/releases/download/moe-"
ICON_BASE_URL = f"https://raw.githubusercontent.com/{TARGET}/main/icons"


@dataclass
class AppCard:
    app_id: str
    name: str
    data_modified: int
    icon_url: str
    description: str
    changelog: str | None
    download_url: str


class CardParser(HTMLParser):
    """Small stdlib parser for Moe's article.app-card grid markup."""

    VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self):
        super().__init__()
        self.cards: list[AppCard] = []
        self.current: dict | None = None
        self.capture: str | None = None
        self.capture_depth = 0
        self.text_parts: list[str] = []
        self.article_depth = 0
        self.class_stack: list[set[str]] = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = set(attrs.get("class", "").split())
        if tag == "article" and "app-card" in classes:
            self.current = {"name": attrs.get("data-name", ""), "data_modified": attrs.get("data-modified", "")}
            self.article_depth = 1
            self.class_stack = [classes]
        elif self.current is not None:
            if tag not in self.VOID_TAGS:
                self.article_depth += 1
                self.class_stack.append(classes)
            if tag == "a" and "app-card-open-link" in classes:
                self.current["app_href"] = attrs.get("href", "")
            elif tag == "a" and "download-link" in classes:
                self.current["download_url"] = attrs.get("href", "")
            elif tag == "img" and any("app-icon" in ancestor for ancestor in self.class_stack):
                self.current["icon_src"] = attrs.get("src", "")
            elif tag == "img" and self.capture is None:
                # Moe currently places the image below .app-icon; accept any
                # image in the article as the icon fallback.
                self.current.setdefault("icon_src", attrs.get("src", ""))
            if "app-description" in classes:
                self.capture = "description"
                self.capture_depth = 1
                self.text_parts = []
            elif "changelog-text" in classes:
                self.capture = "changelog"
                self.capture_depth = 1
                self.text_parts = []
            elif self.capture:
                self.capture_depth += 1

    def handle_endtag(self, tag):
        if self.current is None:
            return
        if tag == "article":
            if self.article_depth != 1:
                return
            self._finish_card()
            return
        if self.capture:
            self.capture_depth -= 1
            if self.capture_depth <= 0:
                self.current[self.capture] = " ".join("".join(self.text_parts).split())
                self.capture = None
                self.text_parts = []
        if self.class_stack:
            self.class_stack.pop()
        self.article_depth -= 1

    def _finish_card(self):
        match = re.search(r"/app/(app_\d+_\d+)", self.current.get("app_href", ""))
        try:
            if match and self.current.get("download_url"):
                self.cards.append(AppCard(
                    app_id=match.group(1),
                    name=self.current["name"],
                    data_modified=int(self.current["data_modified"]),
                    icon_url=urllib.parse.urljoin(BASE_URL, self.current.get("icon_src", "")),
                    description=self.current.get("description", ""),
                    changelog=self.current.get("changelog"),
                    download_url=urllib.parse.urljoin(BASE_URL, self.current["download_url"]),
                ))
        except (KeyError, ValueError):
            pass
        self.current = None
        self.capture = None
        self.article_depth = 0
        self.class_stack = []

    def handle_data(self, data):
        if self.capture:
            self.text_parts.append(data)


# The app IDs and curated labels are copied from Moe's tracked app config.
APP_CONFIG = [
    ("app_1758405429_2536", "carrot", "Carrot", "Weather app, Moe Pro patch"),
    ("app_1757008016_7340", "webssh", "Webssh", "SSH client, Pro patch"),
    ("app_1769231115_3988", "moereddit", "MoeReddit", "Reddit client, MoeReddit build"),
    ("app_1776873562_1009", "infuse-moe-plus", "Infuse (Moe Plus)", "Media player, Moe Plus patch"),
    ("app_1757008016_2941", "infuse-plus-2-5", "Infuse (Plus 2.5)", "Media player, Plus 2.5 patch"),
    ("app_1757018667_5902", "youtube-moe-multi", "YouTube (Moe Multi)", "Multi-tweak loader: YTKillerPlus, DLTube, TubeLRD, YTLite, and more"),
    ("app_1757017627_3645", "youtube-moe-ytk", "YouTube (Moe YTK)", "YTKillerPlus tweak build"),
    ("app_1757008016_5162", "youtube-ytplus-cyan", "YouTube (YTPlus Cyan Edition)", "YTPlus tweak build, Cyan Edition"),
    ("app_1757017764_8118", "youtube-lrd", "YouTube (LRD)", "TubeLRD tweak build"),
    ("app_1757018539_5457", "youtube-dltube-patched", "YouTube (DLTube, Moe Patched)", "DLTube tweak build"),
    ("app_1767418206_7299", "youtube-dltube-cracked", "YouTube (Moe DLTube, Cracked)", "DLTube tweak build, cracked"),
    ("app_1767418254_3524", "youtube-lrd-cracked", "YouTube (Moe LRD, Cracked)", "TubeLRD tweak build, cracked"),
    ("app_1759517364_7181", "youtube-moe-sy", "YouTube (Moe SY)", "SY tweak build"),
    ("app_1757008016_9593", "youtube-ytplus-temp-free", "YouTube (Moe YTPlus, Temp Free)", "YTPlus tweak build"),
    ("app_1770927442_3128", "youtube-music", "YouTube Music", "Ultimate Enhanced tweak build"),
    ("app_1757008016_9180", "instagram-moe-multi", "Instagram (Moe Multi)", "Multi-tweak loader"),
    ("app_1757008016_2176", "instagram-sy", "Instagram (SY)", "SY tweak build"),
    ("app_1757008016_6988", "instagram-dl", "Instagram (DL)", "DL tweak build"),
    ("app_1757008016_8064", "instagram-lrd", "Instagram (LRD)", "LRD tweak build"),
    ("app_1757008016_8023", "instagram-ac", "Instagram (AC)", "AC tweak build"),
    ("app_1757008016_5831", "instagram-bh", "Instagram (BH)", "BH tweak build"),
    ("app_1767395377_5704", "instagram-dl-cracked", "Instagram (DL, Cracked)", "DL tweak build, cracked"),
    ("app_1757008016_2103", "instagram-igformat", "Instagram (IGFormat)", "IGFormat tweak build"),
    ("app_1757008016_8735", "instagram-ink-plus", "Instagram (INK Plus)", "INK Plus tweak build"),
    ("app_1767395338_6014", "instagram-lrd-cracked", "Instagram (LRD, Cracked)", "LRD tweak build, cracked"),
    ("app_1776979936_3686", "instagram-ryukgram", "Instagram (Moe RyukGram)", "RyukGram tweak build"),
    ("app_1767805749_5206", "instagram-nyx-b2-cracked", "Instagram (NYX B2, Cracked)", "NYX tweak build, cracked"),
    ("app_1757008016_8129", "instagram-nyx-b4", "Instagram (NYX B4)", "NYX tweak build"),
    ("app_1770262907_3468", "instagram-regram", "Instagram (Regram)", "Regram OLED tweak build"),
    ("app_1757008016_8648", "instagram-rocket-cracked", "Instagram (Rocket, Cracked)", "Rocket tweak build, cracked"),
    ("app_1758659552_5935", "instagram-sc", "Instagram (SC)", "SC tweak build"),
    ("app_1757008016_6127", "instagram-theta", "Instagram (Theta)", "Theta tweak build"),
    ("app_1757008016_1558", "twitch-bare", "Twitch", "Standard build"),
    ("app_1768431327_4203", "twitch-adfree", "Twitch (Adfree, Moe Control)", "Adfree tweak build"),
    ("app_1776406804_3230", "twitch-tweach", "Twitch (Tweach)", "Tweach build"),
    ("app_1776873777_5494", "twitch-twitchcontrol", "Twitch (Moe TwitchControl)", "TwitchControl build"),
    ("app_1776873611_4164", "twitchv-tweach", "Twitch (Twitchv, Moe Tweach)", "Tweach build"),
]


def request(url: str, *, timeout: int = 60, headers: dict[str, str] | None = None):
    request_headers = {"User-Agent": USER_AGENT}
    if headers:
        request_headers.update(headers)
    return urllib.request.urlopen(urllib.request.Request(url, headers=request_headers), timeout=timeout)


def parse_cards(html: str) -> list[AppCard]:
    parser = CardParser()
    parser.feed(html)
    return parser.cards


def scrape_tracked_apps(tracked_ids: set[str]) -> dict[str, AppCard]:
    found: dict[str, AppCard] = {}
    for page in range(1, PAGE_COUNT + 1):
        with request(f"{BASE_URL}/?page={page}") as response:
            html = response.read().decode("utf-8", errors="replace")
        for card in parse_cards(html):
            if card.app_id in tracked_ids:
                found[card.app_id] = card
        if page < PAGE_COUNT:
            time.sleep(PAGE_DELAY_SECONDS)
    return found


def download(url: str, destination: pathlib.Path) -> None:
    with request(url, timeout=300) as response, destination.open("wb") as output:
        while chunk := response.read(1024 * 1024):
            output.write(chunk)


def ipa_info(path: pathlib.Path) -> tuple[str, str, str]:
    with zipfile.ZipFile(path) as ipa:
        info_path = next(
            name for name in ipa.namelist()
            if name.startswith("Payload/") and name.endswith(".app/Info.plist")
        )
        info = plistlib.loads(ipa.read(info_path))
    version = str(info.get("CFBundleShortVersionString") or info["CFBundleVersion"])
    return info["CFBundleIdentifier"], version, str(info.get("MinimumOSVersion", "14.0"))


def sha256(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def upload_release_asset(tag: str, ipa_path: pathlib.Path, asset_name: str) -> str:
    gh("release", "create", tag, "--repo", TARGET, "--target", TARGET_SHA,
       "--title", f"Moe apps {tag.removeprefix('moe-')}", "--notes", "Mirrored from Moe's app source.", str(ipa_path))
    return f"https://github.com/{TARGET}/releases/download/{tag}/{urllib.parse.quote(asset_name)}"


def gh(*args: str) -> None:
    subprocess.run(["gh", *args], check=True)


def main() -> None:
    config_by_id = {
        app_id: {"slug": slug, "name": name, "subtitle": subtitle}
        for app_id, slug, name, subtitle in APP_CONFIG
    }
    scraped = scrape_tracked_apps(set(config_by_id))
    if "app_1769231115_3988" not in scraped:
        raise RuntimeError("MoeReddit was not found on Moe's app source; refusing to drop Moe apps")

    repo_path = pathlib.Path("repo.json")
    repo = json.loads(repo_path.read_text(encoding="utf-8"))
    existing_apps = repo.get("apps", [])
    retained_apps = [app for app in existing_apps if not any(
        version.get("downloadURL", "").startswith(MOE_RELEASE_PREFIX)
        for version in app.get("versions", [])
    )]
    moe_apps = []
    with tempfile.TemporaryDirectory(prefix="ipas-fyi-moe-") as temp:
        temp_dir = pathlib.Path(temp)
        for app_id, app_config in config_by_id.items():
            card = scraped.get(app_id)
            if card is None:
                print(f"::warning::Moe app not found on source: {app_config['name']}")
                continue

            ipa_path = temp_dir / f"{app_config['slug']}.ipa"
            download(card.download_url, ipa_path)
            bundle_id, version, min_os = ipa_info(ipa_path)
            digest = sha256(ipa_path)
            size = ipa_path.stat().st_size
            icon_filename = f"{app_config['slug']}.png"
            if card.icon_url:
                icon_path = pathlib.Path("icons") / icon_filename
                icon_path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    with request(card.icon_url) as response:
                        icon_path.write_bytes(response.read())
                    icon_url = f"{ICON_BASE_URL}/{icon_filename}"
                except Exception as exc:  # noqa: BLE001 - missing icon must not block app sync
                    print(f"::warning::Could not mirror {app_config['name']} icon: {exc}")
                    icon_url = card.icon_url
            else:
                icon_url = ""

            safe_version = re.sub(r"[^A-Za-z0-9._-]", "-", version)
            tag = f"moe-{app_config['slug']}-{safe_version}"
            asset_name = f"{app_config['slug']}.ipa"
            download_url = f"https://github.com/{TARGET}/releases/download/{tag}/{asset_name}"
            existing_release = subprocess.run(
                ["gh", "release", "view", tag, "--repo", TARGET],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            ).returncode == 0
            if not existing_release:
                gh("release", "create", tag, "--repo", TARGET, "--target", TARGET_SHA,
                   "--title", f"Moe {app_config['name']} {version}",
                   "--notes", f"Mirrored from {card.download_url}", str(ipa_path))

            published = dt.datetime.fromtimestamp(card.data_modified, tz=dt.timezone.utc)
            display_version = version
            numeric_tokens = re.findall(r"\d+(?:\.\d+)+", card.name)
            if numeric_tokens and numeric_tokens[-1] != version:
                display_version = f"{version} ({numeric_tokens[-1]})"
            moe_apps.append({
                "name": app_config["name"],
                "bundleIdentifier": bundle_id,
                "developerName": "Moe Apps",
                "iconURL": icon_url,
                "subtitle": app_config["subtitle"],
                "localizedDescription": card.description,
                "version": display_version,
                "versionDate": published.date().isoformat(),
                "size": size,
                "versions": [{
                    "version": display_version,
                    "date": published.isoformat().replace("+00:00", "Z"),
                    "localizedDescription": card.changelog or card.description,
                    "downloadURL": download_url,
                    "size": size,
                    "sha256": digest,
                    "minOSVersion": min_os,
                }],
            })

    if not moe_apps:
        raise RuntimeError("No Moe apps were successfully mirrored; refusing to erase Moe listings")
    repo["apps"] = retained_apps + moe_apps
    repo_path.write_text(json.dumps(repo, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Mirrored {len(moe_apps)} Moe apps from direct source downloads into repo.json")


if __name__ == "__main__":
    main()
