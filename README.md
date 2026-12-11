# ipas.fyi

AltStore source and release sync tools.

## Website

The site is built with Astro and deployed to Cloudflare Pages. Install dependencies with `pnpm install`, run `pnpm dev` locally, and build with `pnpm build`. The build publishes both the site and the AltStore catalog at `/repo.json`.

The existing Cloudflare Pages project is `ipasfyi` (`ipasfyi.pages.dev`). Its build command is `pnpm build` and its output directory is `dist`. To attach the apex domain, open **Workers & Pages → ipasfyi → Custom domains**, choose **Set up a custom domain**, and enter `ipas.fyi`. Cloudflare will check the zone and guide any required DNS or nameserver changes.

## Add this source to AltStore

[<img src="https://img.shields.io/badge/Add%20to-AltStore-007aff?style=for-the-badge" alt="Add to AltStore">](altstore://source?url=https%3A%2F%2Fraw.githubusercontent.com%2FVeryLongDelay%2Fipas.fyi%2Fmain%2Frepo.json)

In AltStore, open **Browse**, tap **+**, and add this source URL:

```text
https://raw.githubusercontent.com/VeryLongDelay/ipas.fyi/main/repo.json
```

## Run the release sync

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run:

```sh
uv sync --locked
uv run --locked python scripts/sync-neofreebird.py
```

The sync workflow publishes the latest NeoFreeBird IPAs to this repository's GitHub Releases and updates `repo.json`. For Moe apps, it adapts the scraper and pipeline from [Moe AltStore](https://github.com/MountainofPenguin/moe-altstore): it downloads IPAs from Moe's source site, reads their bundle metadata, and mirrors the IPAs and icons to this repository. The sync scripts need `GITHUB_REPOSITORY`, `GITHUB_SHA`, and `GH_TOKEN` to be set, plus the GitHub CLI (`gh`) installed and authenticated. GitHub Actions provides these automatically.
