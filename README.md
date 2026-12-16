# PitFusion

A real-time FRC pit display that fuses [Nexus](https://frc.nexus/) and
[The Blue Alliance](https://www.thebluealliance.com/) into one screen — live queuing,
countdown, bumper color, rankings, alerts, pit map, EPA stats, Lovat opponent intel, and the event livestream.

Single HTML file, no framework, no build step.

## Use it

**[pitfusion.com](https://pitfusion.com)** — nothing to install or configure. Runs on a
Cloudflare Worker; API keys are held server-side, so nothing sensitive is in the page.

## Run your own copy

Download or clone the repository and run **`public/Start PitFUSION.bat`** on Windows. It
starts the local dashboard server and its loopback-only Lovat API proxy. On first launch,
open **⚙ Settings** and enter your own Nexus and Blue Alliance API keys (a YouTube Data
API key is optional — it's only used to auto-detect a live webcast). Lovat credentials belong
only in the ignored **`.env`** file; they are never sent to the browser.

Full guide: **[docs/self-hosting.md](docs/self-hosting.md)**.

## Repository layout

| Path | What it is |
|------|------------|
| `public/` | Static assets served directly by the Worker — `index.html` (the whole app), `config.js` (non-secret config only), images, `_headers`. |
| `worker.js` | The Cloudflare Worker. Runs only for `/api/*` (`run_worker_first`); proxies `/api/nexus/*`, `/api/tba/*`, `/api/youtube/*` to the real APIs, injecting keys from secrets. |
| `wrangler.toml`, `.dev.vars.example` | Worker config; the three hosted secrets are `NEXUS_API_KEY`, `TBA_API_KEY`, `YOUTUBE_API_KEY`. |
| `tools/` | Lovat/Meshtastic pit-side bridge, internet-side sender, and Python dependencies. |
| `.env.example` | Example local Lovat API key and optional bridge/sender environment configuration; copy to `.env` and keep `.env` uncommitted. |
| `docs/` | Self-hosting guide, custom-theme guide, the hosting-migration design doc. |

One codebase runs both ways: it detects **hosted** mode on `pitfusion.com` / `*.workers.dev`
(calls go through the proxy) and **self-hosted** mode everywhere else (calls go direct
with your keys).

## Lovat / Meshtastic Opponent Intel

PitFUSION's Lovat integration adds a dedicated **Lovat** tab with opponent intel for
up to the next three matches, pinned strategy notes, an optional five-minute-before-queue
popup, and a post-qualification alliance-captain tracker. The integration supports two
sources: **Internet** (the default, through the dashboard device's private local proxy) or an
optional local **Meshtastic bridge**.

### Internet Lovat setup (default)

1. Copy **`.env.example`** to the repository root as **`.env`**.
2. Create an `lvt-` API key in Lovat Manager and set `LOVAT_API_KEY` in `.env`.
   Lovat's official API returns team category metrics; the proxy requests
   `/v1/analysis/category/team/{team}` for each opponent.
3. Run **`public/Start PitFUSION.bat`**. It serves the dashboard at `http://localhost:8080/`
   and the private Lovat proxy at `http://localhost:8080/api/lovat`.

The local service binds only to `127.0.0.1`, validates the browser origin and Host header,
keeps the Lovat key server-side, and does not enable cross-origin access. The API key must belong to a verified Lovat team and have permission to read the selected
scouting sources. These are aggregate team metrics across the tournaments and source teams
allowed by that Lovat account's source filters; configure those filters in Lovat if you want
the data scoped to a particular event. See the [official Lovat API reference](https://api.lovat.app/v1/doc/)
and [API guide](https://github.com/HighlanderRobotics/lovat/blob/main/apps/learn/src/content/docs/guides/lovat-api.md).

### Optional Meshtastic setup

The radio bridge and sender remain separate optional components. Their simulator and
transport configuration is documented in `.env.example`; the standard launcher no longer
starts the bridge automatically.

The frontend `public/config.js` contains only non-secret Lovat settings. Do **not** put a
real Lovat API key in that file; `.env` is ignored by Git and read only by the local server.

### Simulator mode

The bridge and sender include simulator switches for testing without a live radio. Use
`BRIDGE_SIMULATOR_MODE=true` for the pit-side bridge and, on the sender node,
`SENDER_SIMULATOR_MODE=true` plus `SENDER_SIMULATOR_NO_RADIO=true` to exercise the
transport and validation logic without Meshtastic hardware.

The optional radio bridge only accepts browser requests from `BRIDGE_ALLOWED_ORIGINS` (default:
the hosted PitFUSION site, localhost development origins, and `null` for a file-opened
dashboard). Add your exact self-hosted dashboard origin to that comma-separated setting.
The HTTP `/api/simulate` POST endpoint is disabled unless `BRIDGE_SIMULATOR_MODE=true`.
If `LOVAT_API_KEY` is missing, rejected, or lacks permission to read the selected scouting
sources, opponent records are explicitly marked unavailable. The dashboard never invents
scouting metrics.

### Regression tests

Run the local Lovat proxy tests from the repository root:

```powershell
python -m unittest tools.test_lovat_local_server
```

## Credits

Powered by [The Blue Alliance](https://www.thebluealliance.com/) · data from
[Nexus](https://frc.nexus/) · EPA from [Statbotics](https://www.statbotics.io/) ·
Lovat opponent intelligence via the official API · optional Meshtastic bridge · inspired by
[Pulse](https://pulsefrc.app/). Home team: [Team 88 TJ²](https://www.tj2.org/).

## License

[MIT](LICENSE).
