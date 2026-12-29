# Dimplex System M (UHI) ↔ Home Assistant

Connect a **Dimplex System M** heat pump (driven by the **UHI** controller
software) to **Home Assistant**. Everything here uses only the *existing* UHI
interfaces (REST + Socket.IO) — **the UHI itself is never modified**.

> Tested with UHI firmware **4.3.4**.

> Unofficial community project. Not affiliated with or endorsed by
> Glen Dimplex. "Dimplex" and "System M" are trademarks of their owners.

## What's in this repo

| Folder | Purpose |
|--------|---------|
| [`custom_components/dimplex_uhi/`](custom_components/dimplex_uhi/) | Native Home Assistant custom component `dimplex_uhi` (recommended); docs in [`ha-integration/README.md`](ha-integration/README.md), tests in [`tests/`](tests/). |
| [`ha-bridge/`](ha-bridge/) | Optional UHI → MQTT bridge test setup (Docker Compose: Mosquitto + HA + bridge + SSH tunnel). |
| [`tools/`](tools/) | Helper scripts: SSH tunnel, firewall allow-rule, name/metadata generator. |

## Two ways to use it

### 1. Native integration (recommended)

Install the custom component and add it through the HA UI. See
[`ha-integration/README.md`](ha-integration/README.md).

- Install via HACS (custom repository, type *Integration*) **or** copy
  `custom_components/dimplex_uhi` into `config/custom_components`.
- Restart HA → *Settings → Devices & Services → Add Integration → Dimplex
  System M (UHI)* → enter the UHI host/port.

When running HA in Docker, you can mount the component directly instead of
copying it (changes show up after an HA restart):

```yaml
# docker-compose.yml
services:
  homeassistant:
    image: ghcr.io/home-assistant/home-assistant:stable
    volumes:
      - ./config:/config
      - ./dimplex-ha-system-m/custom_components/dimplex_uhi:/config/custom_components/dimplex_uhi:ro
```

```bash
# or with plain docker run
docker run -d --name homeassistant \
  -v "$PWD/config:/config" \
  -v "$PWD/dimplex-ha-system-m/custom_components/dimplex_uhi:/config/custom_components/dimplex_uhi:ro" \
  ghcr.io/home-assistant/home-assistant:stable
```

### 2. MQTT bridge (test setup)

A decoupled Docker Compose stack that publishes UHI data to HA via MQTT
discovery. See [`ha-bridge/README.md`](ha-bridge/README.md).

```bash
cd ha-bridge
docker compose up --build -d
```

## Reaching UHI through its firewall

The UHI firewall **blocks the API port (tcp/80)** from the network but allows
SSH (tcp/22) and loopback. Pick **one** of the options below so Home Assistant
can read/write the API. Option A is recommended (no UHI change).

### SSH access to the UHI

Both options need SSH as user `pi`. Dimplex does not hand out its password;
the only way is to set your own on the UHI's SD card (a Raspberry Pi):

1. Switch the heat pump controller off and take the SD card out of the UHI.
   Make a backup image first, e.g. `sudo dd if=/dev/sdX of=uhi-backup.img bs=4M`.
2. Mount the card's root partition (ext4, the larger one) on a Linux PC,
   e.g. at `/mnt/uhi`.
3. Either set a new password for `pi`: create a hash with
   `openssl passwd -6` and replace the second field of the `pi:` line in
   `/mnt/uhi/etc/shadow` (`pi:<hash>:...`) with it,
4. or add your SSH public key (no password needed afterwards, as the Docker
   tunnel requires):
   ```bash
   sudo mkdir -p /mnt/uhi/home/pi/.ssh
   cat ~/.ssh/id_ed25519.pub | sudo tee -a /mnt/uhi/home/pi/.ssh/authorized_keys
   sudo chown -R --reference=/mnt/uhi/home/pi /mnt/uhi/home/pi/.ssh
   sudo chmod 700 /mnt/uhi/home/pi/.ssh
   sudo chmod 600 /mnt/uhi/home/pi/.ssh/authorized_keys
   ```
5. Unmount, put the card back and switch the controller on.

### Option A — SSH tunnel (no UHI change, firewall stays on)

The API is forwarded over SSH to `127.0.0.1:<API_PORT>` on the device, where it
is reachable locally.

**A1 — Docker (part of the bridge stack, persistent).**
Needs SSH **key** auth (a container cannot type a password):

```bash
cd ha-bridge
ssh-keygen -t ed25519 -N '' -f ../tools/tunnel/keys/id_uhi
ssh-copy-id -i ../tools/tunnel/keys/id_uhi.pub pi@<UHI_IP>   # one-time password
docker compose up -d --build
docker compose logs -f uhi-tunnel
```

Other services then reach UHI at `http://uhi-tunnel:8080`. The container source
is in [`tools/tunnel/`](tools/tunnel/).

**A2 — Standalone script (no Docker).** Prompts for the connection details and
the local port to use; works with password auth:

```bash
tools/dimplex_uhi_tunnel.sh
# then point HA / the bridge at http://localhost:<LOCAL_PORT>
```

### Option B — Open a targeted firewall rule (patches UHI)

Keeps the firewall enabled but adds an allow rule for the API port from one
source IP/CIDR, and patches the UHI firewall source so it survives a re-lock.
Re-run after a UHI update.

```bash
tools/dimplex_uhi_firewall.sh
```

See [`tools/`](tools/) for both scripts. They are interactive (prompt for
`SSH_USER`/`SSH_HOST`/`SSH_PORT`/`SSH_KEY`).

## Icons / branding

The official Dimplex artwork for the `dimplex_uhi` domain lives in
[`custom_components/dimplex_uhi/brand/`](custom_components/dimplex_uhi/brand/).
Home Assistant 2026.3+ serves it directly from there; older versions only
show it once submitted to the
[home-assistant/brands](https://github.com/home-assistant/brands) repo under
`custom_integrations/dimplex_uhi/`.

## Regenerating name/metadata files

Run from the repository root (requires the UHI sources next to the repo):

```bash
python3 tools/extract_names.py --uhi-root ../uhi
```

## Linting

Python code (integration, bridge and tools) is checked with
[ruff](https://docs.astral.sh/ruff/); the configuration is in `ruff.toml`.
Run it from the repository root:

```bash
uvx ruff check .        # report
uvx ruff check . --fix  # apply safe fixes
```

The same check runs on GitHub for every push and pull request.

## Releases

Releases are built by GitHub Actions when a version tag is pushed:

1. Set `version` in `custom_components/dimplex_uhi/manifest.json`
   (e.g. `0.2.0`) and commit it. If the release was tested against a newer UHI
   version, also set `TESTED_UHI_VERSION` in `custom_components/dimplex_uhi/const.py`:
   the update entity blocks UHI updates to a newer major version than this and
   warns about newer minor/patch versions.
2. Tag and push: `git tag v0.2.0 && git push origin v0.2.0`

The workflow checks that the tag matches the manifest version, runs ruff and
the integration tests, and publishes a GitHub release with generated notes and
`dimplex_uhi.zip` (the integration folder, for manual installation). Tags with a
suffix such as `v0.2.0-beta.1` are published as pre-release.
