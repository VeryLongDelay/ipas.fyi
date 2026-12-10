# ipas.fyi

Feather source and release sync tools.

## Run the release sync

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run:

```sh
uv sync --locked
uv run --locked python scripts/sync-neofreebird.py
```

The sync script publishes the latest NeoFreeBird IPAs to this repository's GitHub Releases and updates `repo.json`. It needs `GITHUB_REPOSITORY`, `GITHUB_SHA`, and `GH_TOKEN` to be set, plus the GitHub CLI (`gh`) installed and authenticated. GitHub Actions provides these automatically.
