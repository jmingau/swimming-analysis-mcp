from __future__ import annotations

import json
from pathlib import Path
from typing import Any
import httpx

from .base import BaseCloudStorageDriver, RemoteCloudFile


class BaiduPanDriver(BaseCloudStorageDriver):
    """Baidu Cloud storage driver for remote file sync."""

    DEFAULT_BASE_URL = "https://pan.baidu.com/rest/2.0/xpan/file"
    DEFAULT_APP_ID = 250528
    DEFAULT_USER_AGENT = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 13_0) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )

    def __init__(self, config: dict[str, Any], logger):
        super().__init__(config, logger)
        self.base_url = str(self.config.get("api_base_url", self.DEFAULT_BASE_URL)).rstrip("/")
        self.remote_dir = str(self.config.get("remote_dir", "/")) or "/"
        self.app_id = int(self.config.get("app_id", self.DEFAULT_APP_ID))
        self.cookie_path = Path(self.config.get("cookie_file", "~/.baidu_pan_cookies.json")).expanduser()
        self.session = httpx.Client(
            headers={
                "User-Agent": self.DEFAULT_USER_AGENT,
                "Accept": "application/json, text/plain, */*",
            },
            timeout=30.0,
        )
        self._load_cookie_file()

    def authorize(self) -> None:
        if self._is_authorized():
            self.logger.info("Baidu Pan authorization succeeded using existing cookies.")
            return

        self.logger.info("Attempting Baidu Pan authorization from config values.")
        self._set_auth_cookies_from_config()

        if self._is_authorized():
            self.logger.info("Baidu Pan authorization succeeded after loading config cookies.")
            self._save_cookie_file()
            return

        raise RuntimeError(
            "Baidu Pan authorization failed. Please verify BDUSS/STOKEN or cookie configuration."
        )

    def list_files(self) -> list[RemoteCloudFile]:
        self.authorize()
        files: list[RemoteCloudFile] = []
        queue = [self.remote_dir]
        limit = 100
        self.logger.info("Listing remote files in Baidu Pan directory: %s", self.remote_dir)

        while queue:
            current_dir = queue.pop(0)
            start = 0
            while True:
                params = {
                    "method": "list",
                    "dir": current_dir,
                    "web": 1,
                    "start": start,
                    "num": limit,
                    "order": "time",
                    "desc": 1,
                }
                response = self.session.get(self.base_url, params=params)
                response.raise_for_status()
                data = self._parse_json_response(response)
                entries = data.get("list", [])
                if not entries:
                    break

                for item in entries:
                    if item.get("isdir") == 1:
                        entry_path = item.get("path")
                        if entry_path:
                            queue.append(entry_path)
                        continue

                    path = item.get("path")
                    if not path:
                        continue

                    files.append(
                        RemoteCloudFile(
                            remote_path=path,
                            name=Path(path).name,
                            size=int(item.get("size", 0) or 0),
                            md5=item.get("dlink_md5") or item.get("md5"),
                            modified_time=str(item.get("server_mtime", "")),
                        )
                    )

                if len(entries) < limit:
                    break
                start += limit

        self.logger.info("Found %d remote files in Baidu Pan.", len(files))
        return files

    def download_file(self, remote_path: str) -> bytes:
        self.authorize()
        params = {
            "method": "download",
            "path": remote_path,
            "app_id": self.app_id,
            "web": 1,
        }
        response = self.session.get(self.base_url, params=params, follow_redirects=True)
        response.raise_for_status()

        if response.headers.get("Content-Type", "").startswith("application/json"):
            data = self._parse_json_response(response)
            raise RuntimeError(
                f"Failed to download {remote_path}: {data.get('errno')} {data.get('error_msg', '')}"
            )

        self.logger.info("Downloaded %s (%s bytes) from Baidu Pan.", remote_path, len(response.content))
        return response.content

    # ---------------------------------------------------------------------
    # Internal helpers
    # ---------------------------------------------------------------------

    def _set_auth_cookies_from_config(self) -> None:
        cookie_values = {}
        for config_name, cookie_name in (
            ("bduss", "BDUSS"),
            ("stoken", "STOKEN"),
            ("pc_login_user", "PC_LOGIN_USER"),
            ("login_union", "LOGIN_UNION"),
        ):
            value = self.config.get(config_name)
            if value:
                cookie_values[cookie_name] = value

        if cookie_values:
            self.session.cookies.update(cookie_values)

    def _load_cookie_file(self) -> None:
        if not self.cookie_path.exists():
            return
        try:
            raw = json.loads(self.cookie_path.read_text(encoding="utf-8"))
            self.session.cookies.update(raw)
            self.logger.info("Loaded Baidu Pan cookies from %s", self.cookie_path)
        except Exception as exc:
            self.logger.warning("Failed to load Baidu Pan cookie file: %s", exc)

    def _save_cookie_file(self) -> None:
        try:
            self.cookie_path.parent.mkdir(parents=True, exist_ok=True)
            self.cookie_path.write_text(
                json.dumps(dict(self.session.cookies), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            self.logger.info("Saved Baidu Pan cookies to %s", self.cookie_path)
        except Exception as exc:
            self.logger.warning("Failed to save Baidu Pan cookie file: %s", exc)

    def _check_auth(self) -> bool:
        try:
            params = {
                "method": "list",
                "dir": self.remote_dir,
                "web": 1,
                "start": 0,
                "num": 1,
                "order": "time",
                "desc": 1,
            }
            response = self.session.get(self.base_url, params=params)
            response.raise_for_status()
            data = self._parse_json_response(response)
            return data.get("errno", 0) == 0
        except Exception as exc:
            self.logger.debug("Baidu Pan auth check failed: %s", exc)
            return False

    def _is_authorized(self) -> bool:
        return self._check_auth()

    def _parse_json_response(self, response: httpx.Response) -> dict[str, Any]:
        try:
            return response.json()
        except Exception as exc:
            raise RuntimeError(f"Invalid JSON response from Baidu Pan: {exc}") from exc
