# -*- coding: utf-8 -*-
"""자체 업데이트(표준 라이브러리만 사용, Qt 없음).

흐름: check() -> download() -> launch_installer() 하고 호출한 쪽이 곧바로 앱을 끝낸다(그다음은 installer.py).
모든 호출은 막힌다(blocking). GUI 는 작업 스레드에서 부른다.
"""
import errno
import hashlib
import http.client
import json
import os
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass, field
from typing import List, Optional

from . import version as _version
from . import config as _config
from . import installer

MAX_ITEMS, MAX_TEXT = 10, 200
CERT_FAIL_REASON = "보안 인증서를 확인하지 못했어요"
DISK_FULL = "디스크 공간이 부족해요"
USER_AGENT = "WinCover-updater"
HTTP_TIMEOUT = 20
ZIP_NAME = "WinCover-app.zip"


class UpdateError(Exception):
    """사람이 읽을 한국어 메시지를 담는다."""


class UpdateCancelled(Exception):
    pass


@dataclass
class Package:
    url: str
    size: int
    sha256: str


@dataclass
class Manifest:
    version: int
    date: str
    note: str
    app: Package
    items: List[str] = field(default_factory=list)

    def is_newer_than(self, build):
        return build > 0 and self.version > build


@dataclass
class CheckResult:
    kind: str                      # 'none' | 'available' | 'failed' | 'disabled'
    manifest: Optional[Manifest] = None
    reason: Optional[str] = None


def _parse_package(j):
    if not isinstance(j, dict):
        return None
    url, size, sha = j.get("url"), j.get("size"), j.get("sha256")
    if not isinstance(url, str) or isinstance(size, bool) or not isinstance(size, int) \
            or not isinstance(sha, str):
        return None
    if not url or size <= 0 or len(sha) != 64:
        return None
    try:
        int(sha, 16)
    except ValueError:
        return None
    return Package(url=url, size=size, sha256=sha.lower())


def parse_manifest(text):
    """판 정보 json 글자 -> Manifest. 형식이 틀리면 None."""
    try:
        j = json.loads(text)
    except (ValueError, TypeError):
        return None
    if not isinstance(j, dict):
        return None
    v = j.get("version")
    if isinstance(v, bool):
        return None
    if isinstance(v, str):
        try:
            v = int(v)
        except ValueError:
            return None
    if not isinstance(v, int) or v <= 0:
        return None
    app = _parse_package(j.get("app"))
    if app is None:
        return None
    note, raw = j.get("note"), j.get("items")
    note = note.strip()[:MAX_TEXT] if isinstance(note, str) else ""
    items = []
    if isinstance(raw, list):
        items = [i.strip()[:MAX_TEXT] for i in raw if isinstance(i, str) and i.strip()][:MAX_ITEMS]
    date = j.get("date")
    return Manifest(version=v, date=date if isinstance(date, str) else "",
                    note=note, app=app, items=items)


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _need_https(url):
    """업데이트는 암호화된 주소에서만 받는다(시험용으로 이 PC 안의 주소만 예외)."""
    u = urllib.parse.urlsplit(url)
    if u.scheme != "https" and u.hostname != "127.0.0.1":
        raise ValueError("https 주소가 아니에요")


def _is_cert_error(e):
    if isinstance(e, ssl.SSLCertVerificationError):
        return True
    if isinstance(e, urllib.error.URLError):
        r = e.reason
        return isinstance(r, ssl.SSLCertVerificationError) or \
            (isinstance(r, ssl.SSLError) and "CERTIFICATE" in str(r).upper())
    return False


def prime_windows_roots(url):
    """Windows curl.exe(schannel)로 한 번 접속해 모자란 최상위 인증서를 Windows 가 받아 오게 한다."""
    root = os.environ.get("SystemRoot", r"C:\Windows")
    curl = os.path.join(root, "System32", "curl.exe")
    if not os.path.isfile(curl):
        return
    try:
        subprocess.run([curl, "-s", "-I", "--max-time", "15", url],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        pass


class Updater:
    def __init__(self, build=None, url=None, work_dir=None, stall_timeout=60.0, io_timeout=10.0, prime_roots=None):
        self.build = _version.BUILD if build is None else build
        self.url = _version.UPDATE_URL if url is None else url
        self.work_dir = work_dir or _config.UPDATE_DIR
        self.stall_timeout, self.io_timeout = stall_timeout, io_timeout
        self._prime_roots = prime_roots or prime_windows_roots

    @property
    def frozen(self):
        return bool(getattr(sys, "frozen", False))

    @property
    def enabled(self):
        return self.frozen and self.build > 0 and bool(self.url)

    # ---- 기록 ----
    def note(self, line):
        try:
            os.makedirs(self.work_dir, exist_ok=True)
            with open(os.path.join(self.work_dir, "update.log"), "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%dT%H:%M:%S ") + line + "\n")
        except OSError:
            pass

    # ---- 접속 ----
    def _open(self, url, timeout, start=0):
        _need_https(url)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        if start:
            req.add_header("Range", "bytes=%d-" % start)
        res = urllib.request.urlopen(req, timeout=timeout)
        try:
            _need_https(res.geturl())       # 다른 주소로 넘겨졌을 때도
        except ValueError:
            res.close()
            raise
        return res

    def _cert_retry(self, url, f):
        try:
            return f()
        except (urllib.error.URLError, ssl.SSLError) as e:
            if not _is_cert_error(e):
                raise
            self.note("인증서 확인 실패: %s -> Windows 인증서 받아 오기 후 다시" % e)
            self._prime_roots(url)
            try:
                return f()
            except (urllib.error.URLError, ssl.SSLError) as e2:
                if _is_cert_error(e2):
                    self.note("다시 해도 인증서 확인 실패: %s" % e2)
                    raise _CertFail() from e2
                raise

    # ---- 확인 ----
    def check(self):
        if not self.enabled:
            return CheckResult("disabled")
        try:
            return self._cert_retry(self.url, self._check_once)
        except _CertFail:
            return CheckResult("failed", None, CERT_FAIL_REASON)
        except Exception as e:  # 인터넷 없음 등: 조용히 failed
            self.note("새 판 확인 실패: %r" % (e,))
            return CheckResult("failed")

    def _check_once(self):
        with self._open(self.url, HTTP_TIMEOUT) as res:
            if res.status != 200:
                return CheckResult("failed")
            text = res.read(1024 * 1024).decode("utf-8-sig", errors="replace")
        m = parse_manifest(text)
        if m is None:
            return CheckResult("failed")
        return CheckResult("available" if m.is_newer_than(self.build) else "none", m)

    # ---- 받기 ----
    def download(self, pkg, name=ZIP_NAME, on_progress=None, cancelled=None):
        """pkg 를 받아 크기·SHA-256 을 확인하고 경로를 돌려준다."""
        os.makedirs(self.work_dir, exist_ok=True)
        dest = os.path.join(self.work_dir, name)
        try:
            if os.path.isfile(dest) and os.path.getsize(dest) == pkg.size \
                    and file_sha256(dest) == pkg.sha256:
                if on_progress:
                    on_progress(pkg.size)
                return dest
        except OSError:
            pass
        try:
            return self._cert_retry(
                pkg.url, lambda: self._download_once(pkg, dest, on_progress, cancelled))
        except _CertFail:
            raise UpdateError(CERT_FAIL_REASON)
        except (UpdateError, UpdateCancelled):
            raise
        except (OSError, http.client.HTTPException) as e:
            self.note("받기 실패: %r" % (e,))
            raise UpdateError(DISK_FULL if getattr(e, "errno", 0) == errno.ENOSPC else "인터넷에 연결하지 못했어요")

    def _download_once(self, pkg, dest, on_progress, cancelled):
        """끊기거나 멈추면 받은 데부터 이어 받는다. stall_timeout 동안 하나도 못 받으면 그만둔다."""
        part, got, res, last = dest + ".part", 0, None, None
        try:
            with open(part, "wb") as out:
                while got < pkg.size:
                    if cancelled and cancelled():
                        raise UpdateCancelled()
                    chunk = b""
                    try:
                        if res is None:
                            res = self._open(pkg.url, self.io_timeout, got)
                            if got and res.status != 206:       # 이어 보내 주지 않는 서버면 처음부터
                                out.seek(0)
                                out.truncate()
                                got = 0
                        chunk = res.read(64 * 1024)
                    except urllib.error.HTTPError as e:
                        raise UpdateError("파일을 받지 못했어요 (%d)" % e.code)
                    except (OSError, http.client.HTTPException) as e:
                        if last is None:
                            raise
                        if res is not None:
                            self.note("받다가 끊김(%d): %r" % (got, e))
                    if chunk:
                        out.write(chunk)
                        got += len(chunk)
                        last = time.monotonic()
                        if on_progress:
                            on_progress(min(got, pkg.size))
                        continue
                    if res is not None:
                        res.close()
                        if res.length == 0:         # 서버가 가진 것은 이게 전부다
                            break
                        res = None
                    if last is None or time.monotonic() - last > self.stall_timeout:
                        raise UpdateError("인터넷 연결이 끊겼어요")
                    time.sleep(0.5)
            if got != pkg.size:
                raise UpdateError("받은 파일이 잘못됐어요")
            if file_sha256(part) != pkg.sha256:
                raise UpdateError("받은 파일이 손상됐어요")
            os.replace(part, dest)
            return dest
        finally:
            if res is not None:
                res.close()
            installer.drop(part)

    # ---- 설치 ----
    def unpack(self, zip_path):
        """받은 새 버전을 풀고, 실행 파일이 든 폴더를 돌려준다."""
        stage = os.path.join(self.work_dir, "stage")
        if not installer.drop(stage):
            raise UpdateError("지난번에 받은 파일을 지우지 못했어요")
        try:
            with zipfile.ZipFile(zip_path) as z:
                z.extractall(stage)
        except OSError as e:
            self.note("풀기 실패: %r" % (e,))
            raise UpdateError(DISK_FULL if e.errno == errno.ENOSPC else "받은 파일을 풀지 못했어요")
        pkg = os.path.join(stage, "WinCover")
        if not (os.path.isfile(os.path.join(pkg, installer.EXE_NAME)) and os.path.isdir(os.path.join(pkg, installer.LIB))):
            raise UpdateError("받은 파일이 잘못됐어요")
        return pkg

    def launch_installer(self, zip_path, exe=None, pid=None, timeout=180):
        """새 버전에게 설치를 맡긴다(installer.py). 새 파일을 다 갖다 놓고 이 앱이 끝나기를 기다리면 그 프로세스를
        돌려준다. 그 전에 잘못되면 UpdateError 를 내고, 이 앱은 그대로 쓰면 된다. 몇 초 걸린다."""
        pkg = self.unpack(zip_path)
        ready = installer.ready_path(self.work_dir)
        installer.drop(ready)
        self.note("install %s" % pkg)
        p = subprocess.Popen([os.path.join(pkg, installer.EXE_NAME), "--install", exe or sys.executable,
                              str(pid or os.getpid()), self.work_dir],
                             cwd=self.work_dir, env=installer.child_env(), close_fds=True)
        end = time.monotonic() + timeout            # 관리자 권한을 묻는 창이 떠 있을 수도 있다
        while not os.path.exists(ready):
            if p.poll() is not None or time.monotonic() > end:
                if p.poll() is None:
                    p.kill()
                self.note("설치 못 함: %s" % p.poll())
                raise UpdateError("새 버전을 설치하지 못했어요")
            time.sleep(0.1)
        return p

    def clean_up(self):
        """설치가 끝났으면 풀어 놓은 것과 받은 파일을 지운다."""
        stage = os.path.join(self.work_dir, "stage")
        if os.path.isdir(stage) and not installer.busy(self.work_dir):
            installer.drop(stage)
            installer.drop(os.path.join(self.work_dir, ZIP_NAME))


class _CertFail(Exception):
    pass

