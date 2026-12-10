# ipas.fyi

Feather source and release sync tools.

## Add this source to Feather

[<img src="https://img.shields.io/badge/Add%20to-Feather-6b5bff?style=for-the-badge" alt="Add to Feather">](feather://source/https://raw.githubusercontent.com/VeryLongDelay/ipas.fyi/main/repo.json)

On iPhone or iPad, tap **Add to Feather** to open the source in Feather. If the button does not open Feather, copy this catalog URL and add it from Feather's **Sources** tab:

```text
https://raw.githubusercontent.com/VeryLongDelay/ipas.fyi/main/repo.json
```

## Run the release sync

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run:

```sh
uv sync --locked
uv run --locked python scripts/sync-neofreebird.py
```

The sync script publishes the latest NeoFreeBird IPAs to this repository's GitHub Releases and updates `repo.json`. It needs `GITHUB_REPOSITORY`, `GITHUB_SHA`, and `GH_TOKEN` to be set, plus the GitHub CLI (`gh`) installed and authenticated. GitHub Actions provides these automatically.
