from __future__ import annotations

import json, os, time
from pathlib import Path
from typing import Any, List, Optional, Dict, Generator

import httpx

from .base import BaseCloudStorageDriver, RemoteCloudFile, CloudDriverResult


AUTH_BASE = "https://openapi.baidu.com"
API_BASE = "https://pan.baidu.com"
SCOPE = "basic,netdisk"
HEADER = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"}
_ERRORNO_MESSAGES_ = {
    -1: "权益已过期",
    -3: "文件不存在",
    -6: "身份验证失败",
    -7: "文件或目录名错误或无权访问",
    -8: "文件或目录已存在",
    -9: "文件或目录不存在",
    0: "请求成功",
    2: "参数错误",
    6: "不允许接入用户数据",
    10: "转存文件已经存在",
    11: "用户不存在(uid不存在)",
    12: "批量转存出错",
    111: "有其他异步任务正在执行",
    133: "播放广告",
    255: "转存数量太多",
    2131: "该分享不存在",
    20011: "应用审核中，仅限前10个完成OAuth授权的用户测试应用",
    20012: "访问超限，调用次数已达上限，触发限流",
    20013: "权限不足，当前应用无接口权限",
    31023: "参数错误",
    31024: "没有访问权限",
    31034: "命中接口频控",
    31045: "access_token验证未通过",
    31061: "文件已存在",
    31062: "文件名无效",
    31064: "上传路径错误",
    31066: "文件名不存在",
    31190: "文件不存在",
    31299: "第一个分片的大小小于4MB",
    31301: "非音视频文件",
    31304: "视频格式不支持播放",
    31326: "命中防盗链",
    31338: "当前视频码率太高暂不支持流畅播放",
    31339: "非法媒体文件",
    31341: "视频正在转码",
    31346: "视频转码失败",
    31347: "当前视频太长，暂不支持在线播放",
    31355: "参数异常",
    31360: "url过期",
    31362: "签名错误",
    31363: "分片缺失",
    31364: "超出分片大小限制",
    31365: "文件总大小超限",
    31649: "字幕不存在",
    42202: "文件个数超过相册容量上限",
    42203: "相册不存在",
    42210: "部分文件添加失败",
    42211: "获取图片分辨率失败",
    42212: "共享目录文件上传者信息查询失败",
    42213: "共享目录鉴权失败",
    42214: "获取文件详情失败",
    42905: "查询用户名失败",
    50002: "播单id不存在"
}


# Baidu Pan (Baidu Yun) Driver Implementation
class BaiduPanDriver(BaseCloudStorageDriver):
    """Baidu Cloud storage driver for remote file sync."""

    def _initialize(self) -> None:
        required_keys = ["app_key", "secret_key", "remote_dir"]
        for key in required_keys:
            if not self.config.get(key):
                raise ValueError(f"Baidu Pan driver requires '{key}' in configuration.")
        self.base_url = self.config.get("base_url", API_BASE)
        self.remote_dir = self.config.get("remote_dir")
        self.archive_dir = self.config.get("archive_dir", {self.remote_dir})
        self.app_key = self.config.get("app_key")
        self.secret_key = self.config.get("secret_key")
        self.auth_base_url = self.config.get("auth_base_url", AUTH_BASE)
        self.scope = self.config.get("scope", SCOPE)
        root_dir = Path(__file__).parent.parent.parent.parent.parent
        data_dir = os.getenv("DATA_DIR", root_dir / "data")
        token_file = self.config.get("token_file")
        if token_file:
            token_file = Path(token_file)
            if not token_file.is_absolute():
                # 如果 token_file 是相对路径，判断它路径是否指向 data_dir 下，如果是则使用 data_dir 作为基准路径，否则使用根目录作为基准路径
                if token_file.parent == Path("."):
                    token_file = data_dir / token_file
                else:
                    token_file = root_dir / token_file
        else:
            token_file = Path(data_dir) / ".baidu_pan_token.json"
        self.token_file = token_file
        self.auth = BaiduPanAuth(
            app_key=self.app_key,
            secret_key=self.secret_key,
            token_file=self.token_file,
            auth_url=self.auth_base_url,
            scope=self.scope,
        )

    def authorize(self) -> None:
        self.auth.refresh_token()

    def list_files(self) -> Generator[List[RemoteCloudFile], None, None]:
        """List files in the configured remote directory, yielding them in batches."""
        access_token = self.auth.get_access_token()
        chunk_size = self.config.get("chunk_size", 100)
        offset = 0
        while True:
            params = {
                "method": "list",
                "access_token": access_token,
                "dir": self.remote_dir, #目录名称，以/开头的绝对路径, 默认为/路径包含中文时需要UrlEncode编码
                "order": "time",
                "start": offset,
                "desc": "0",
                "limit": (chunk_size + 1),  # 请求比 chunk_size 多一个，以判断是否有下一页
            }
            self.logger.info(f"Listing files in remote directory {self.remote_dir} with offset {offset} and chunk size {chunk_size}")
            resp = httpx.get(
                    f"{self.base_url}/rest/2.0/xpan/file",
                    params=params,
                    headers=HEADER,
                    timeout=30,
                )
            data = resp.json()
            has_next = False
            if data.get("errno") == 0: 
                files = []
                folder_num = 0
                for item in data.get("list", []):
                    if item.get("isdir") == 0:  # 只处理文件，跳过目录
                        files.append(
                            RemoteCloudFile(
                                remote_path=item.get("path"),
                                name=item.get("server_filename"),
                                size=item.get("size"),
                                md5=item.get("md5"),
                                modified_time=item.get("server_mtime"),
                                fs_id=item.get("fs_id"),
                            )
                        )
                    else:
                        folder_num += 1
                self.logger.info(f"Successfully listed files in {self.remote_dir}: received {len(files)} files")
                has_next = len(files) > (chunk_size - folder_num)  # 如果文件数量超过 chunk_size 减去目录数量，说明还有下一页
                if has_next:
                    files = files[:-1]  # 截取当前页的文件列表
                yield files
            else:
                error_code = data.get("errno")  
                raise RuntimeError(f"Failed to list files in remote directory: {_ERRORNO_MESSAGES_.get(error_code, 'Unknown error')}")
            if not has_next:
                break  # 最后一页
            offset += chunk_size

    def download_file(self, remote_file: RemoteCloudFile) -> Optional[bytes]:
        """
        Download a single remote file and return its content as bytes.
        """
        access_token = self.auth.get_access_token()
        # 先用 filemetas 获取下载链接 dlink
        params = {
            "method": "filemetas",
            "access_token": access_token,
            "fsids": json.dumps([remote_file.fs_id]),  # filemetas 接口需要 fs_id 列表
            "dlink": "1",
        }
        self.logger.info(f"Requesting download link for remote file {remote_file.remote_path} (fs_id={remote_file.fs_id})")
        resp = httpx.get(
            f"{self.base_url}/rest/2.0/xpan/file",
            params=params,
            headers=HEADER,
            timeout=30,
        )
        data = resp.json()
        if data.get("errno") != 0:
            error_code = data.get("errno")
            raise RuntimeError(f"Failed to get download link for {remote_file.remote_path}: {error_code} - {_ERRORNO_MESSAGES_.get(error_code, 'Unknown error')}")

        # filemetas 返回的列表在 info 键下（不是 list）
        file_list = data.get("list") or data.get("info")
        if not file_list:
            raise RuntimeError(f"No file info returned for {remote_file.remote_path} when requesting download link.")

        file_info = file_list[0]
        dlink = file_info.get("dlink")
        if not dlink:
            raise RuntimeError(f"Failed to get download link for {remote_file.remote_path}: No download link found.")

        # 下载（dlink 需要带 access_token 参数）,并且需要设置 User-Agent 为 "pan.baidu.com"
        headers = HEADER.copy()
        headers["User-Agent"] = "pan.baidu.com"
        self.logger.info(f"Downloading file {remote_file.remote_path} (fs_id={remote_file.fs_id})")
        dlink = f"{dlink}&access_token={access_token}"
        dl_resp = httpx.get(
            dlink,
            headers=headers,
            timeout=60,
            follow_redirects=True,  # 允许重定向，下载链接可能会重定向到实际的文件存储地址
        )
        if dl_resp.status_code == 200:
            self.logger.info(f"Successfully downloaded file {remote_file.remote_path} (fs_id={remote_file.fs_id})")
            return dl_resp.content
        raise RuntimeError(f"Failed to download file from {dl_resp.url}: HTTP {dl_resp.status_code}; response: {dl_resp.text}")

    def archive_file(self, remote_file: RemoteCloudFile, target: str) -> CloudDriverResult:
        """
        百度网盘只有在应用目录下才允许做移动或删除操作，如果 remote_dir 不在应用目录下，我们无法真正移动或删除文件。
        """
        # 首先在远程目录下创建目标子目录，同时也可以作为判断是否有权限，是在应用目录下
        result = self._exists_access_dir(target)
        if not result.success or not result.details:
            # 无法创建目标目录，说明没有权限进行移动或删除操作，记录警告日志后直接返回
            return result
        # 目标目录存在或创建成功，继续进行移动操作
        access_token = self.auth.get_access_token()
        params = {
            "method": "filemanager",
            "access_token": access_token,
            "opera": "move",
        }
        payload = {'async': '1',
                   'ondup':'overwrite',
                   'filelist': json.dumps([{
                       "path": remote_file.remote_path,
                       "dest": result.details,
                       "newname": remote_file.name
                   }])
                   }
        try:
            resp = httpx.post(
                f"{self.base_url}/rest/2.0/xpan/file",
                params=params,
                data=payload,
                headers=HEADER,
                timeout=30,
            )
            data = resp.json()
            errno_code = data.get("errno")
            if errno_code == 0:
                return CloudDriverResult(success=True, message=f"File {remote_file.name} archived successfully.")
            return CloudDriverResult(success=False, message=f"Failed to archive file {remote_file.name}.{errno_code} - {_ERRORNO_MESSAGES_.get(errno_code, 'Unknown error')}")
        except httpx.HTTPError as exc:
            return CloudDriverResult(success=False, message=f"Network error while archiving file {remote_file.name}: {exc}")

    def _exists_access_dir(self, target: str) -> CloudDriverResult:
        """在远程目录下创建子目录"""
        access_token = self.auth.get_access_token()
        params = {
            "method": "create",
            "access_token": access_token,
        }
        path = f"{self.archive_dir}/{target}"
        body = {"path": path, "isdir": 1, "rtype": 0}

        try:
            resp = httpx.post(
                f"{self.base_url}/rest/2.0/xpan/file",
                params=params,
                data=body,
                headers={**HEADER, "Content-Type": "application/json"},
                timeout=30,
            )
            data = resp.json()
            errno = data.get("errno")
            if errno == 0 or errno == -8:  # errno -8 表示目录已存在，这两种情况都说明目标目录现在是存在的，可以继续后续的移动或删除操作
                return CloudDriverResult(success=True, message=f"Target directory exists or created successfully.", details=path)
            return CloudDriverResult(success=False, 
                                    message=f"Failed to create target directory '{path}'. {errno} - {_ERRORNO_MESSAGES_.get(errno, 'Unknown error')}") 
        except httpx.HTTPError as exc:
            return CloudDriverResult(success=False, message=f"Network error while creating target directory: {exc}") 


# ==================== 百度网盘 OAuth 认证 ====================
class BaiduPanAuth:
    """百度网盘 OAuth 2.0 认证管理。"""

    def __init__(self, app_key: str, secret_key: str, 
                 token_file: str,
                 auth_url: str = AUTH_BASE,
                 scope: str = SCOPE):
        self.app_key = app_key
        self.secret_key = secret_key
        self.token_file = Path(token_file)
        self.token_file.parent.mkdir(parents=True, exist_ok=True)
        self.token_data: Optional[Dict[str, Any]] = self._load_token()
        self.auth_base_url = auth_url
        self.scope = scope

    def _load_token(self) -> Optional[Dict[str, Any]]:
        """从 token 文件加载 token 数据，如果文件不存在或无效则返回 None。"""
        if self.token_file.exists():
            with self.token_file.open(encoding="utf-8") as f:
                return json.load(f)
        return None

    def _save_token(self, token_data: Dict[str, Any]):
        """将 token 数据保存到文件中。"""
        self.token_data = token_data
        with self.token_file.open("w", encoding="utf-8") as f:
            json.dump(token_data, f, ensure_ascii=False, indent=2)

    def refresh_token(self):
        """用 refresh_token 刷新 access_token。"""
        if not self.token_data:
            self.device_auth()
            return
        
        # 检查 token 是否过期
        if time.time() > (self.token_data.get("expires_at", 0) - 60):
            refresh_token = self.token_data.get("refresh_token")
            if refresh_token:
                params = {
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_token,
                    "client_id": self.app_key,
                    "client_secret": self.secret_key,
                }
                response = httpx.get(f"{self.auth_base_url}/oauth/2.0/token", params=params)
                data = response.json()
                if "access_token" in data:
                    data["expires_at"] = time.time() + int(data.get("expires_in", 0))
                    self._save_token(data)
                    return
                else:
                    self.device_auth()
            else:
                self.device_auth()

    def get_access_token(self) -> Optional[str]:
        """获取当前有效的 access_token，如果没有则尝试刷新或重新授权。"""
        # 刷新 token 如果需要
        self.refresh_token()
        return self.token_data.get("access_token")

    def device_auth(self):
        """设备码授权流程，适用于没有浏览器环境的设备。"""
        # 首先获取设备码
        params = {
            "response_type": "device_code",
            "client_id": self.app_key,
            "scope": self.scope,
        }
        response = httpx.get(f"{self.auth_base_url}/oauth/2.0/device/code", params=params)
        data = response.json()
        device_code = data.get("device_code")
        user_code = data.get("user_code")
        verification_uri = data.get("verification_uri") or data.get("verification_url")
        # 输出提示用户进行授权
        self.logger.info(f"请访问 {verification_uri} 并输入以下代码进行授权: {user_code}")

        # 然后轮询检查授权状态，直到用户完成授权
        expires_in = int(data.get("expires_in", 0))
        interval = data.get("interval", 5)
        running = 0
        while running < expires_in:
            time.sleep(interval)
            running += interval
            params = {
                "grant_type": "device_token",
                "code": device_code,
                "client_id": self.app_key,
                "client_secret": self.secret_key,
            }
            response = httpx.get(f"{self.auth_base_url}/oauth/2.0/token", params=params)
            data = response.json()
            if "access_token" in data:
                data["expires_at"] = time.time() + int(data.get("expires_in", 0))
                self._save_token(data)
                self.logger.info("授权成功！")
                break
            elif data.get("error") == "authorization_pending":
                continue  # 用户还未授权，继续轮询
            else:
                self.logger.warning(f"授权失败: {data.get('error_description', data.get('error'))}")
                break
