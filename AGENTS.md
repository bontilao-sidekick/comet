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

Left in on purpose:

- `comet/cometnet/` and the `COMETNET_*` settings: the torrent queue imports them. Nothing starts them.
- The `kodi_setup_codes` table: keeps the database usable by the official image too.
- The `kodi` and `chilllink` options in `comet/api/endpoints/stream.py`: anyone with
  the token can use them, but they only change how results are formatted.
- Other debrid services and torrent sources: switch them off with settings. Deleting them makes merges conflict.

## Run

Comet refuses to start unless `CONFIGURE_PAGE_PASSWORD` and `PUBLIC_API_TOKEN` are both set. Upstream starts without
them and leaves routes open. Also set `ADMIN_DASHBOARD_PASSWORD` and, for the compose file, `POSTGRES_PASSWORD`.

```sh
cd deployment   # put the settings in .env here
docker compose up -d --build
```

Moving from the official image: if it generated the token, copy it from `data/public_api_token.txt` into
`PUBLIC_API_TOKEN` so installed add-ons keep working.

The compose project name decides which database volume is used. Run from `deployment/`, the project is called
`deployment` and starts with an empty `deployment_postgres_data`; the old data stays in its own volume, unused.
To keep the existing database:

1. Find the old name: `docker volume ls` shows `<project>_postgres_data`, for example `comet_postgres_data`.
2. Back up the database, then run `docker compose down` (never with `-v`) in the old folder. Both files use the same container names.
3. Put `COMPOSE_PROJECT_NAME=<project>` in `deployment/.env`, with the old `POSTGRES_USER`, `POSTGRES_PASSWORD` and
   `POSTGRES_DB`. Changing the password there does not change it in an existing database.
4. Check that `docker compose config` lists the old volume name under `volumes:`, then start.

## Test

```sh
docker build --target builder -t comet-fork-tests .
docker run --rm -v "$PWD":/src:ro -w /work --tmpfs /work:exec comet-fork-tests \
  sh -c 'cp -r /src/. . && /app/.venv/bin/python -m pytest -q -p no:cacheprovider'
```

If the route test fails, protect the new route or remove it. Only add it to `ALLOWED` if strangers must reach it.
It turns on every setting that is a plain on/off switch; a route behind any other kind of setting is not seen. It also
fails when middleware is added: check that the middleware answers nothing by itself, then add it to `MIDDLEWARE`.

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
