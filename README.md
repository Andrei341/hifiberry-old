# HiFiBerryOS Classic (Legacy Port 81 + Auto Radio Sync) for Home Assistant

This is a maintained legacy fork of [willholdoway/hifiberry](https://github.com/willholdoway/hifiberry) designed specifically for **classic HiFiBerryOS** (using `pyhifiberry` and Socket.IO API on **port 81**) running on older hardware such as **Raspberry Pi 3 (1 GB RAM)** where newer HBOS NG builds are too heavy.

## What's Added in This Fork
* **Classic HiFiBerryOS Support (Port 81):** Preserves full compatibility with `audiocontrol2` Socket.IO API and local push updates.
* **Instant Radio Station Switching via MPD:** Plays your favourite internet radio stations directly through local MPD (port 6600) with zero UI lag and URL caching.
* **Automatic Favourites Sync & Station Logos:** Automatically fetches your saved stations and their logos directly from `/etc/beocreate/radio.json` on your HiFiBerry device.

---

## Setup Instructions

### 1. One-time setup on your HiFiBerryOS device (via SSH)
To allow Home Assistant to automatically sync your favourite radio stations list and logos, create a symbolic link to `radio.json` in the Beocreate web directory:

```bash
ln -sf /etc/beocreate/radio.json /opt/beocreate/beo-views/default/radio.json
```

*(Make sure `bind_to_address "any"` is enabled in `/etc/mpd.conf` — it is enabled by default in HiFiBerryOS).*

### 2. Install in Home Assistant (via HACS)
1. Open **HACS** -> **Integrations** -> three dots in top right -> **Custom repositories**.
2. Add this repository URL with category **Integration**.
3. Install **HiFiBerryOS Classic (Legacy + Radio)** and restart Home Assistant.
4. Go to **Settings** -> **Devices & services** -> **Add Integration** -> **HiFiBerryOS Classic**.
5. Enter your HiFiBerry IP address and port **`81`**.

## Credits & License
Based on the original work by [@willholdoway](https://github.com/willholdoway/hifiberry) and [@dgomes](https://github.com). Released under the **CC0-1.0** public domain license.
