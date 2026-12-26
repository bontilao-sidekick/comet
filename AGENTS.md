# Thin fork of Comet

A modified version of [g0ldyy/comet](https://github.com/g0ldyy/comet), started in December 2026 from v2.59.0 and
still under GPL-3.0. It is meant to face the internet, so the rule is: **nothing answers without a
password or token unless it is on the list in `tests/test_route_protection.py`.** Keep the diff with upstream small.

## What we removed

| Removed | Why |
| --- | --- |
| Kodi pairing, add-on and docs | `POST /kodi/generate_setup_code` gave `PUBLIC_API_TOKEN` to anyone. |
| CometNet routes, standalone server, start-up, dashboard tab, docs | Peer-to-peer network that accepts anonymous peers. |
| ChillLink routes | Only for the Chillio app. |
| Torznab feed | Only for Sonarr, Radarr and similar clients. Torznab *sources* still work. |
| `/docs`, `/openapi.json` | Listed every route when API protection was off. |
| `PUBLIC_METRICS_API`, Prometheus without a token | Let anyone read metrics. |

Left in on purpose, all unreachable from outside:

- `comet/cometnet/` and the `COMETNET_*` settings: the torrent queue imports them. Nothing starts them.
- The `kodi_setup_codes` table: keeps the database usable by the official image too.
- The `kodi` and `chilllink` options in `comet/api/endpoints/stream.py`: they only change how results are formatted.
- Other debrid services and torrent sources: switch them off with settings. Deleting them makes merges conflict.

## Run

Set `CONFIGURE_PAGE_PASSWORD` and `ADMIN_DASHBOARD_PASSWORD`. **With neither `CONFIGURE_PAGE_PASSWORD` nor
`PUBLIC_API_TOKEN` set, Comet leaves the setup page and all Stremio routes open.**

```sh
docker build -t comet-fork .
```

`deployment/docker-compose.yml` still names the official image, `g0ldyy/comet`. Change it to `comet-fork`.

## Test

```sh
docker build --target builder -t comet-fork-tests .
docker run --rm -v "$PWD":/src:ro -w /work --tmpfs /work:exec comet-fork-tests \
  sh -c 'cp -r /src/. . && /app/.venv/bin/python -m pytest -q -p no:cacheprovider'
```

If the route test fails, protect the new route or remove it. Only add it to `ALLOWED` if strangers must reach it.

## Merge upstream

```sh
git fetch upstream --tags
git switch -c merge-vX.Y.Z main
git merge vX.Y.Z
```

- "Deleted by us" conflicts: `git rm` the file again.
- `comet/api/app.py`: keep our shorter router list. Look closely at any router upstream added.
- Run all tests, then start the image against a copy of the database before replacing the live one.

GitHub Actions is off for this repository because every upstream workflow publishes images or releases. Remove those
workflows before turning it on. Never open issues or pull requests on `g0ldyy/comet` from here: pass
`--repo bontilao-sidekick/comet` to `gh`, which otherwise picks the parent.
