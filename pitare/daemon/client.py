"""Client HTTP/JSON pour l'API locale du daemon Elementum (127.0.0.1 uniquement)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote, urljoin

import requests


class DaemonError(Exception):
    """Erreur de communication avec le daemon (absent, indisponible, reponse invalide)."""


@dataclass
class TorrentResult:
    title: str
    uri: str
    quality: str = ""
    size: int = 0
    seeders: int = 0
    source: str = ""
    media_type: str = ""
    extra: dict = field(default_factory=dict)


class ElementumClient:
    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 7070,
        api_prefix: str = "",
        timeout: float = 15.0,
        session: requests.Session | None = None,
    ) -> None:
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("le client ne communique qu'avec une adresse locale (127.0.0.1)")
        self.host = host
        self.port = port
        self.api_prefix = api_prefix.strip("/")
        self.timeout = timeout
        self._session = session or requests.Session()

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def _url(self, path: str) -> str:
        prefix = f"/{self.api_prefix}" if self.api_prefix else ""
        return f"{self.base_url}{prefix}/{path.lstrip('/')}"

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        try:
            resp = self._session.get(self._url(path), params=params, timeout=self.timeout)
        except requests.RequestException as exc:
            raise DaemonError(f"daemon injoignable sur {self.base_url}: {exc}") from exc
        if resp.status_code >= 400:
            raise DaemonError(f"erreur daemon ({resp.status_code}) sur /{path}")
        try:
            return resp.json()
        except ValueError as exc:
            raise DaemonError(f"reponse non JSON du daemon sur /{path}") from exc

    def _post(self, path: str, payload: dict[str, Any] | None = None) -> Any:
        try:
            resp = self._session.post(self._url(path), json=payload or {}, timeout=self.timeout)
        except requests.RequestException as exc:
            raise DaemonError(f"daemon injoignable sur {self.base_url}: {exc}") from exc
        if resp.status_code >= 400:
            raise DaemonError(f"erreur daemon ({resp.status_code}) sur /{path}")
        try:
            return resp.json()
        except ValueError:
            return {}

    def ping(self) -> bool:
        try:
            self._get("status")
            return True
        except DaemonError:
            return False

    def search(self, query: str, media_type: str | None = None) -> list[TorrentResult]:
        params: dict[str, Any] = {"query": query}
        if media_type:
            params["type"] = media_type
        data = self._get("search", params=params)
        items = data.get("results", data) if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise DaemonError("format de reponse /search inattendu")
        return [self._normalize(item) for item in items if isinstance(item, dict)]

    def resolve(self, uri: str) -> dict:
        data = self._get("resolve", params={"uri": uri})
        if not isinstance(data, dict):
            raise DaemonError("format de reponse /resolve inattendu")
        return data

    def stream_url(self, uri: str, file_index: int | None = None) -> str:
        payload: dict[str, Any] = {"uri": uri}
        if file_index is not None:
            payload["file"] = file_index
        data = self._post("stream", payload)
        url = data.get("url") or data.get("stream")
        if not url:
            raise DaemonError("le daemon n'a pas renvoye d'URL de stream")
        if url.startswith("/"):
            url = urljoin(self.base_url + "/", url.lstrip("/"))
        return url

    def status(self, torrent_id: str | None = None) -> dict:
        params = {"id": torrent_id} if torrent_id else None
        data = self._get("status", params=params)
        if not isinstance(data, dict):
            raise DaemonError("format de reponse /status inattendu")
        return data

    def control_torrent(self, action: str, torrent_id: str) -> dict:
        if action not in ("pause", "resume", "delete"):
            raise DaemonError(f"action inconnue: {action}")
        return self._post(action, {"id": torrent_id})

    def files(self, uri: str) -> list[dict]:
        data = self._get("files", params={"uri": quote(uri, safe="")})
        items = data.get("files", data) if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise DaemonError("format de reponse /files inattendu")
        return [f for f in items if isinstance(f, dict)]

    @staticmethod
    def _normalize(item: dict) -> TorrentResult:
        return TorrentResult(
            title=str(item.get("title") or item.get("name") or ""),
            uri=str(item.get("uri") or item.get("magnet") or ""),
            quality=str(item.get("quality") or ""),
            size=int(item.get("size") or 0),
            seeders=int(item.get("seeders") or 0),
            source=str(item.get("source") or item.get("provider") or ""),
            media_type=str(item.get("type") or ""),
            extra={k: v for k, v in item.items()},
        )
