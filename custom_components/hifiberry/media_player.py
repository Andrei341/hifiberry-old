import re
import time
"""Hifiberry Platform with Radio Station selector."""
import asyncio
import logging
import aiohttp

from homeassistant.components.media_player import (
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
)
from homeassistant.components.media_player.const import MediaType
from homeassistant.const import (
    STATE_IDLE,
    STATE_PAUSED,
    STATE_PLAYING,
)
from pyhifiberry.audiocontrol2sio import Audiocontrol2SIO
from .const import DATA_HIFIBERRY, DOMAIN

SUPPORT_HIFIBERRY = (
    MediaPlayerEntityFeature.PAUSE
    | MediaPlayerEntityFeature.VOLUME_SET
    | MediaPlayerEntityFeature.VOLUME_MUTE
    | MediaPlayerEntityFeature.PREVIOUS_TRACK
    | MediaPlayerEntityFeature.NEXT_TRACK
    | MediaPlayerEntityFeature.STOP
    | MediaPlayerEntityFeature.PLAY
    | MediaPlayerEntityFeature.VOLUME_STEP
    | MediaPlayerEntityFeature.TURN_OFF
    | MediaPlayerEntityFeature.SELECT_SOURCE
)

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass, config_entry, async_add_entities):
    """Set up the hifiberry media player platform."""
    data = hass.data[DOMAIN][config_entry.entry_id]
    audiocontrol2 = data[DATA_HIFIBERRY]
    uid = config_entry.entry_id
    host = config_entry.data["host"]
    name = f"hifiberry {host}"
    base_url = f"http://{host}:{config_entry.data['port']}"
    entity = HifiberryMediaPlayer(audiocontrol2, uid, name, base_url, host)
    async_add_entities([entity])


class HifiberryMediaPlayer(MediaPlayerEntity):
    """Hifiberry Media Player Object."""

    should_poll = False

    def __init__(self, audiocontrol2: Audiocontrol2SIO, uid, name, base_url, host):
        """Initialize the media player."""
        self._audiocontrol2 = audiocontrol2
        self._uid = uid
        self._name = name
        self._base_url = base_url
        self._host = host
        self._muted = audiocontrol2.volume.percent == 0
        self._muted_volume = audiocontrol2.volume.percent
        self._current_station = None

    @property
    def available(self) -> bool:
        """Return true if device is responding."""
        return self._audiocontrol2.connected

    @property
    def unique_id(self):
        """Return the unique id for the entity."""
        return self._uid

    @property
    def device_info(self):
        """Return device info for this device."""
        return {
            "identifiers": {(DOMAIN, self.unique_id)},
            "name": self.name,
            "manufacturer": "Hifiberry",
        }

    async def async_added_to_hass(self) -> None:
        """Run when this Entity has been added to HA."""
        await self._audiocontrol2.volume.get()
        self._audiocontrol2.metadata.add_callback(self.schedule_update_ha_state)
        self._audiocontrol2.volume.add_callback(self.schedule_update_ha_state)

    async def async_will_remove_from_hass(self) -> None:
        """Entity being removed from hass."""
        await self._audiocontrol2.disconnect()

    @property
    def media_content_type(self):
        """Content type of current playing media."""
        return MediaType.MUSIC

    @property
    def state(self):
        """Return the state of the device."""
        status = self._audiocontrol2.metadata.playerState
        if status == "paused":
            return STATE_PAUSED
        if status == "playing":
            return STATE_PLAYING
        return STATE_IDLE

    @property
    def media_position_updated_at(self):
        """When was the position of the current playing media valid."""
        return self._audiocontrol2.metadata.positionupdate

    @property
    def media_title(self):
        """Title of current playing media."""
        cid = self._get_101_cid()
        if cid:
            if time.monotonic() - self._meta101_ts > 12:
                self.hass.async_create_task(self._poll_101(cid))
            if self._meta101.get("title"):
                return self._meta101["title"]
        t = self._audiocontrol2.metadata.title
        if t and "{" in t:
            t = None
        return t or self._cur or self._current_station

    @property
    def media_artist(self):
        """Artist of current playing media."""
        if self._get_101_cid() and self._meta101.get("artist"):
            return self._meta101["artist"]
        a = self._audiocontrol2.metadata.artist
        if a and "{" in a:
            return None
        return a

    @property
    def media_album_name(self):
        """Album name of current playing media."""
        if self._get_101_cid() and self._meta101.get("album"):
            return self._meta101["album"]
        alb = self._audiocontrol2.metadata.albumTitle
        if alb and "{" in alb:
            return None
        return alb

    @property
    def media_album_artist(self):
        """Album artist of current playing media."""
        return self._audiocontrol2.metadata.albumArtist

    @property
    def media_track(self):
        """Track number of current playing media."""
        return self._audiocontrol2.metadata.tracknumber

    @property
    def media_image_remotely_accessible(self) -> bool:
        """Allow browser to load cover directly over HTTPS without HA proxy issues."""
        url = self.media_image_url
        return bool(url and url.startswith("https://"))

    @property
    def media_image_url(self):
        """Image url of current playing media (101.ru cover -> iTunes cover -> HiFiBerry art -> station logo)."""
        url = None
        if self._get_101_cid() and self._meta101.get("cover"):
            url = self._meta101["cover"]
        else:
            artist = self._audiocontrol2.metadata.artist
            title = self._audiocontrol2.metadata.title
            if artist and title:
                key = f"{artist} - {title}"
                if key not in self._covers:
                    self._covers[key] = None
                    self.hass.async_create_task(self._fetch_cover(artist, title, key))
                if self._covers.get(key):
                    url = self._covers[key]

        if not url:
            art_url = self._audiocontrol2.metadata.artUrl
            external_art_url = self._audiocontrol2.metadata.externalArtUrl
            if art_url is not None:
                if art_url.startswith("static/"):
                    url = external_art_url or self._imgs.get(self._cur)
                elif art_url.startswith("artwork/"):
                    url = f"{self._base_url}/{art_url}"
                else:
                    url = art_url
            else:
                url = external_art_url or self._imgs.get(self._cur)

        if not url:
            return None
        if url.startswith("//"):
            return f"https:{url}"
        if url.startswith("http://") and not url.startswith(self._base_url):
            return url.replace("http://", "https://", 1)
        return url

    @property
    def volume_level(self):
        """Volume level of the media player (0..1)."""
        return int(self._audiocontrol2.volume.percent) / 100

    @property
    def is_volume_muted(self):
        """Boolean if volume is currently muted."""
        return self._muted

    @property
    def name(self):
        """Return the name of the device."""
        return self._name

    @property
    def source(self):
        """Name of the current input source / radio station."""
        return self._current_station or self._audiocontrol2.metadata.playerName

    @property
    def supported_features(self):
        """Flag of media commands that are supported."""
        return SUPPORT_HIFIBERRY

    async def async_media_next_track(self):
        """Send media_next command to media player."""
        await self._audiocontrol2.player.next()

    async def async_media_previous_track(self):
        """Send media_previous command to media player."""
        await self._audiocontrol2.player.previous()

    async def async_media_play(self):
        """Send media_play command to media player."""
        await self._audiocontrol2.player.play()

    async def async_media_pause(self):
        """Send media_pause command to media player."""
        await self._audiocontrol2.player.pause()

    async def async_media_stop(self):
        """Send media_stop command to media player."""
        await self._audiocontrol2.player.pause()

    async def async_volume_up(self):
        """Service to send the hifiberry the command for volume up."""
        await self._audiocontrol2.volume.set(min(100, self._audiocontrol2.volume.percent + 5))

    async def async_volume_down(self):
        """Service to send the hifiberry the command for volume down."""
        await self._audiocontrol2.volume.set(max(0, self._audiocontrol2.volume.percent - 5))

    async def async_set_volume_level(self, volume):
        """Send volume_set command to media player."""
        if volume < 0:
            volume = 0
        elif volume > 1:
            volume = 1
        await self._audiocontrol2.volume.set(int(volume * 100))
        self._volume = volume * 100

    async def async_mute_volume(self, mute):
        """Mute. Emulated with set_volume_level."""
        if mute:
            self._muted_volume = self.volume_level * 100
            await self._audiocontrol2.volume.set(0)
        else:
            await self._audiocontrol2.volume.set(int(self._muted_volume))
        self._muted = mute

    async def async_turn_off(self):
        """Turn off device."""
        return await self._audiocontrol2.poweroff()
    _st = {}
    _imgs = {}
    _keys = {}
    _url_keys = {}
    _meta101 = {}
    _meta101_ts = 0.0
    _res = {}
    _covers = {}
    _ts = 0.0
    _cur = None

    async def _fetch_cover(self, artist: str, title: str, key: str) -> None:
        """Fetch high-res album/artist artwork from iTunes Search API."""
        api = "https" + "://itunes." + "apple." + "com/search"
        try:
            async with aiohttp.ClientSession() as s:
                async with s.get(api, params={"term": f"{artist} {title}", "media": "music", "limit": 1}, timeout=4) as r:
                    if r.status == 200:
                        data = await r.json(content_type=None)
                        results = data.get("results", [])
                        if results and results[0].get("artworkUrl100"):
                            found_artist = results[0].get("artistName", "").lower()
                            if artist.lower() in found_artist or found_artist in artist.lower():
                                cover = results[0]["artworkUrl100"].replace("100x100bb", "600x600bb")
                                self._covers[key] = cover
                                self.async_write_ha_state()
        except Exception as e:
            _LOGGER.debug("Cover lookup failed for %s: %s", key, e)

    async def _poll_101(self, cid: str) -> None:
        api = "https" + "://101." + f"ru/api/channel/getTrackOnAir/{cid}"
        try:
            async with aiohttp.ClientSession() as s:
                async with s.get(api, headers={"User-Agent": "Mozilla/5.0"}, timeout=4) as r:
                    if r.status == 200:
                        d = await r.json(content_type=None)
                        if d.get("status") == 1 and isinstance(d.get("result"), dict):
                            sh = d["result"].get("short", {})
                            cov = sh.get("cover", {})
                            alb = sh.get("album", {})
                            self._meta101 = {
                                "artist": sh.get("titleExecutor"),
                                "title": sh.get("titleTrack"),
                                "album": alb.get("albumTitle") if isinstance(alb, dict) else None,
                                "cover": cov.get("cover400") or cov.get("coverHTTP") or cov.get("cover300"),
                            }
                            self._meta101_ts = time.monotonic()
                            self.async_write_ha_state()
        except Exception as e:
            _LOGGER.debug("101.ru metadata error: %s", e)

    def _get_101_cid(self):
        k = self._keys.get(self._cur, "") if self._cur else ""
        if k.startswith("101_"):
            return k.split("_", 1)[1]
        s_url = getattr(self._audiocontrol2.metadata, "streamUrl", None) or ""
        if "101." + "ru/stream/" in s_url:
            m = re.search(r"/(\d+)(?:\?|$)", s_url)
            if m:
                return m.group(1)
        return None

    async def _sync(self):
        h = self._base_url.split("://")[1].split(":")[0]
        try:
            async with aiohttp.ClientSession() as s:
                async with s.get(f"http://{h}/views/default/radio.json", timeout=3) as r:
                    if r.status == 200:
                        d = await r.json(content_type=None)
                        fav_dict = d.get("favourites", {})
                        self._st = {v["title"]: v["url"] for v in fav_dict.values() if v.get("url")}
                        self._imgs = {v["title"]: v.get("img") for v in fav_dict.values() if v.get("title")}
                        self._keys = {v["title"]: k for k, v in fav_dict.items() if v.get("title")}
                        self._url_keys = {v["url"]: k for k, v in fav_dict.items() if v.get("url")}
                        self._ts = time.monotonic()
                        self.async_write_ha_state()
        except Exception as e:
            _LOGGER.warning("Sync radio error: %s", e)

    @property
    def source_list(self):
        if time.monotonic() - self._ts > 60:
            self.hass.async_create_task(self._sync())
        return list(self._st.keys())

    async def async_select_source(self, source):
        if not self._st:
            await self._sync()
        raw_url = self._st.get(source)
        if not raw_url:
            return
        k = self._keys.get(source, "")
        if k.startswith("101_"):
            cid = k.split("_", 1)[1]
            try:
                srv_api = "https" + "://101." + f"ru/api/channel/getServers/{cid}"
                async with aiohttp.ClientSession() as s:
                    async with s.get(srv_api, headers={"User-Agent": "Mozilla/5.0"}, timeout=5) as r:
                        if r.status == 200:
                            srvs = (await r.json(content_type=None)).get("result", [])
                            mp3s = [x["urlStream"] for x in srvs if x.get("urlStream") and ".m3u8" not in x["urlStream"]]
                            if mp3s:
                                raw_url = mp3s[0]
                                self._res.pop(raw_url, None)
            except Exception as e:
                _LOGGER.warning("101.ru fresh token error for %s: %s", source, e)
        u = self._res.get(raw_url)
        if not u:
            u = raw_url
            if "radiotime" in u:
                try:
                    async with aiohttp.ClientSession() as s:
                        async with s.get(u.replace(" ", "%20"), timeout=5) as r:
                            lines = [l.strip() for l in (await r.text()).splitlines() if l.strip().startswith("http")]
                            if lines:
                                u = lines[0]
                                self._res[raw_url] = u
                except Exception as e:
                    _LOGGER.error("Resolve URL error for %s: %s", source, e)
                    return
        h = self._base_url.split("://")[1].split(":")[0]
        try:
            rd, wr = await asyncio.open_connection(h, 6600)
            await rd.readline()
            verb = "load" if any(x in u.lower() for x in (".m3u8", ".m3u", ".pls")) else "add"
            cmd = f'clear\n{verb} "{u}"\nplay\nclose\n'
            wr.write(cmd.encode())
            await wr.drain()
            wr.close()
            await wr.wait_closed()
            self._cur = source
            self._meta101 = {}
            self._meta101_ts = 0.0
            self.async_write_ha_state()
        except Exception as e:
            _LOGGER.error("MPD play error for %s: %s", source, e)
