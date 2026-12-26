<h1 align="center" id="title">☄️ Comet</h1>

<p align="center">
  <a href="https://discord.com/invite/UJEqpT42nb"><img src="https://img.shields.io/badge/Discord-Join%20Us-5865F2?style=flat-square&logo=discord&logoColor=white" /></a>
  <a href="https://stremio-addons.net/addons/comet"><img src="https://img.shields.io/badge/Stremio-Addon-7B3FE4?style=flat-square&logo=stremio&logoColor=white" /></a>
</p>

<p align="center"><img src="https://socialify.git.ci/g0ldyy/comet/image?description=1&font=Inter&forks=1&language=1&name=1&owner=1&pattern=Solid&stargazers=1&theme=Dark" /></p>

> This is a modified, reduced fork of [g0ldyy/comet](https://github.com/g0ldyy/comet). [AGENTS.md](AGENTS.md) lists what was removed and why.

# Features
- Proxy Debrid Streams to allow simultaneous use on multiple IPs!
- IP-Based Max Connection Limit
- Administration Dashboard with Bandwidth Manager, Metrics and more...
- Production-ready [Prometheus and Grafana observability](docs/advanced/07-observability.md)
- Supported Scrapers: Jackett, Prowlarr, Torrentio, Zilean, MediaFusion, Debridio, StremThru, AIOStreams, Comet, Jackettio, TorBox, Nyaa, BitMagnet, TorrentsDB, Peerflix, DMM and SeaDex
- Caching system ft. SQLite / PostgreSQL
- Blazing Fast Background Scraper
- Debrid Account Scraper: Scrape torrents directly from your debrid account library
- [DMM](https://github.com/debridmediamanager/hashlists) Ingester: Automatically download and index Debrid Media Manager hashlists
- Smart Torrent Ranking powered by [TPR](https://github.com/g0ldyy/torrent-parse-rank)
- Proxy support to bypass debrid restrictions
- Real-Debrid, All-Debrid, Premiumize, TorBox, Debrid-Link, Debrider, EasyDebrid, OffCloud and PikPak supported
- Direct Torrent supported
- [Kitsu](https://kitsu.io/) support (anime)
- Adult Content Filter

# Installation
To customize your Comet experience to suit your needs, please first take a look at all the [environment variables](.env-sample)!

## Self Hosted
### From source (developers)
- Clone the repository and enter the folder
    ```sh
    git clone https://github.com/bontilao-sidekick/comet
    cd comet
    ```
- Install dependencies
    ```sh
    pip install uv
    uv sync
    ````
- Start Comet (it refuses to start without these two settings)
    ```sh
    export CONFIGURE_PAGE_PASSWORD=... PUBLIC_API_TOKEN=...
    uv run python -m comet.main
    ````

### Docker / production-style setup

Use the dedicated documentation:

- Beginner step-by-step: [docs/beginner/01-get-started-docker.md](docs/beginner/01-get-started-docker.md)
- Full documentation index: [docs/README.md](docs/README.md)

## Support the Project
Comet is a community-driven project, and your support helps it grow! 🚀

- ❤️ **Donate** via [GitHub Sponsors](https://github.com/sponsors/g0ldyy) or [Ko-fi](https://ko-fi.com/g0ldyy) to support development
- ⭐ **Star the repository** here on GitHub
- ⭐ **Star the add-on** on [stremio-addons.net](https://stremio-addons.net/addons/comet)
- 🐛 **Contribute** by reporting issues, suggesting features, or submitting PRs
