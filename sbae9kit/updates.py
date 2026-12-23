# SPDX-License-Identifier: GPL-2.0-only
"""New versions of an app: asks GitHub for the latest release (stable only:
GitHub's releases/latest leaves out pre-releases and drafts) and compares it
with the version running. Only when the user said yes ("update_check" in the
settings); otherwise the app never goes online.

An update downloads the release's tarball, its .sha256 and its .sig, checks
the tarball against both, unpacks it in the cache folder and runs its
install.sh, the same per-user install as a manual one (no password). Any
failure before install.sh swaps the copy leaves the installed app as it was.

Everything app-specific is in an UpdateConfig; the functions and Updater
take one. Nothing about the user goes out: the user agent is the app's name.

Release signing: each release's tarball has a .sig made with the app's
release key (ssh-keygen -Y sign -n <namespace>). Its public half ships with
the app in a signers file (ssh-keygen's allowed_signers format), and install()
installs nothing whose signature doesn't check against it.

Qt is needed only for Updater, imported on first use: parse_release(),
verify_signature(), install() and the rest work without PySide6."""

import dataclasses
import hashlib
import http.client
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import threading
import time
import urllib.request

from .ae9 import version_tuple

DAY = 24 * 3600
MAX_DOWNLOAD = 50 * 1024 * 1024
TIMEOUT = 20
GITHUB = "https://github.com/"
GITHUB_API = "https://api.github.com/repos/"


@dataclasses.dataclass(frozen=True)
class UpdateConfig:
    """One app's update settings. Only repo, app_id, version, package and
    signers_file have no default; the rest follow from them as both apps lay
    themselves out. `app_root` is where the app runs from (the installed copy,
    a git clone, or anything else): pass the folder above the package."""
    repo: str                   # "owner/Name" on GitHub
    app_id: str                 # "sbae9-sbc": cache, install and key names
    version: str                # the running version
    package: str                # the package in the tarball holding __version__
    signers_file: str           # the allowed_signers file shipped with the app
    app_root: str = None
    user_install: str = None    # default ~/.local/share/<app_id>
    user_agent: str = None      # default "<Name>-update-check": generic
    namespace: str = None       # default "<app_id>-release"
    signer: str = None          # default the namespace
    asset_prefix: str = None    # default "<Name>-": <Name>-1.2.3.tar.gz
    driver_project: str = "SbAe9-Drv"   # "Pairs with SbAe9-Drv v0.14.1"
    cache: str = None           # default $XDG_CACHE_HOME/<app_id>

    def __post_init__(self):
        name = self.name
        defaults = {
            "user_install": os.path.join("~", ".local", "share", self.app_id),
            "user_agent": f"{name}-update-check",
            "namespace": f"{self.app_id}-release",
            "asset_prefix": f"{name}-",
        }
        for k, v in defaults.items():
            if getattr(self, k) is None:
                object.__setattr__(self, k, v)
        object.__setattr__(self, "user_install", os.path.expanduser(self.user_install))
        if self.signer is None:
            object.__setattr__(self, "signer", self.namespace)
        if self.app_root is None:
            object.__setattr__(self, "app_root", os.path.dirname(os.path.dirname(
                os.path.abspath(self.signers_file))))

    @property
    def name(self):
        return self.repo.rsplit("/", 1)[-1]

    @property
    def latest_url(self):
        return f"{GITHUB_API}{self.repo}/releases/latest"

    @property
    def download_prefix(self):
        return f"{GITHUB}{self.repo}/releases/download/"

    @property
    def releases_page(self):
        return f"{GITHUB}{self.repo}/releases"

    @property
    def version_file(self):
        """The file in an unpacked release that holds its __version__."""
        return os.path.join(self.package, "__init__.py")

    def tarball_name(self, version):
        return f"{self.asset_prefix}{version}.tar.gz"

    def cache_dir(self):
        """Where downloads unpack (made when missing)."""
        d = self.cache
        if d is None:
            base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
            d = os.path.join(base, self.app_id)
        os.makedirs(d, exist_ok=True)
        return d


class UpdateError(Exception):
    """A check or an update that failed; the message is for the user."""


class Release:
    """The latest release, from GitHub's answer. `current` is the running
    version newer() compares with; `driver_project` names the driver its
    notes pair it with."""

    def __init__(self, version, notes, page, tarball_url, sha_url, sig_url=None,
                 current=None, driver_project="SbAe9-Drv"):
        self.version = version
        self.notes = notes
        self.page = page
        self.tarball_url = tarball_url
        self.sha_url = sha_url
        self.sig_url = sig_url
        self.current = current
        self.driver_project = driver_project

    @property
    def installable(self):
        """Has everything Update now needs: the tarball, its checksum and its signature."""
        return bool(self.tarball_url and self.sha_url and self.sig_url)

    @property
    def driver(self):
        """The driver version it pairs with ("Pairs with SbAe9-Drv v0.14.1"
        in the notes), or None."""
        m = re.search(r"Pairs with\s+\[?" + re.escape(self.driver_project) + r"\s+v?(\d+(?:\.\d+)+)",
                      self.notes or "")
        return m.group(1) if m else None

    def newer(self, than=None):
        """Newer than `than`, or than the running version."""
        return version_tuple(self.version) > version_tuple(than if than is not None else self.current)

    def driver_behind(self, loaded):
        """The loaded driver is older than the one this release pairs with."""
        want = version_tuple(self.driver or "")
        have = version_tuple(loaded or "")
        return bool(want and have and have < want)


def parse_release(data, config):
    """A Release from the API's JSON; UpdateError when it isn't one we take."""
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        raise UpdateError("GitHub gave no stable release.")
    tag = str(data.get("tag_name") or "").strip()
    if not re.fullmatch(r"v?\d+\.\d+\.\d+", tag):
        # a plain x.y.z only: "v0.27.0-rc1" would read as 0.27.0, and the real
        # 0.27.0 would then never look newer
        raise UpdateError(f"The latest release's tag ({tag or 'none'}) isn't a version.")
    version = tag.lstrip("v")
    want = config.tarball_name(version)
    urls = {a.get("name"): a.get("browser_download_url") for a in data.get("assets") or []
            if isinstance(a, dict)}
    tarball, sha, sig = urls.get(want), urls.get(want + ".sha256"), urls.get(want + ".sig")
    for u in (tarball, sha, sig):
        if u is not None and not str(u).startswith(config.download_prefix):
            tarball = sha = sig = None    # only this repo's own downloads
    return Release(version, str(data.get("body") or ""),
                   str(data.get("html_url") or config.releases_page), tarball, sha, sig,
                   current=config.version, driver_project=config.driver_project)


def http_get(url, limit=MAX_DOWNLOAD, accept=None, *, user_agent):
    """GET `url` (at most `limit` bytes) with only a generic user agent."""
    req = urllib.request.Request(url, headers={"User-Agent": user_agent})
    if accept:
        req.add_header("Accept", accept)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            body = r.read(limit + 1)
    except (OSError, http.client.HTTPException, ValueError) as e:
        # URLError, timeouts, refused connections; a cut-off answer
        # (IncompleteRead); a bad URL (InvalidURL is a ValueError). Kit 0.8.3.
        raise UpdateError(f"Couldn't reach GitHub ({getattr(e, 'reason', e)}).") from e
    if len(body) > limit:
        raise UpdateError("The download is larger than expected.")
    return body


def getter(config):
    """http_get with the app's user agent: get(url, limit=..., accept=None)."""
    def get(url, limit=MAX_DOWNLOAD, accept=None):
        return http_get(url, limit, accept, user_agent=config.user_agent)
    return get


def fetch_latest(config, get=None):
    """The latest stable release, from GitHub."""
    get = get or getter(config)
    try:
        data = json.loads(get(config.latest_url, 2 * 1024 * 1024, "application/vnd.github+json"))
    except ValueError as e:
        raise UpdateError("GitHub's answer couldn't be read.") from e
    return parse_release(data, config)


def install_kind(config, root=None):
    """"user": the copy install.sh makes (Update can replace it); "git": run
    from a clone (update with git pull); "other": a distro package or a copy
    put somewhere else (update it the way it was installed)."""
    root = root or config.app_root
    if os.path.isdir(os.path.join(root, ".git")):
        return "git"
    if os.path.realpath(root) == os.path.realpath(config.user_install):
        return "user"
    return "other"


def _unpack(tar_path, dest):
    with tarfile.open(tar_path) as t:
        if hasattr(tarfile, "data_filter"):
            t.extractall(dest, filter="data")    # no links out, no absolute paths
        else:                                    # Python before 3.12 (and 3.11.4)
            for m in t.getmembers():
                p = os.path.normpath(m.name)
                if p.startswith(("/", "..")) or m.issym() or m.islnk() or m.isdev():
                    raise UpdateError("The download has unexpected files in it.")
            t.extractall(dest)
    tops = [d for d in os.listdir(dest) if os.path.isdir(os.path.join(dest, d))]
    if len(tops) != 1:
        raise UpdateError("The download isn't laid out as a release.")
    return os.path.join(dest, tops[0])


def _version_in(top, config):
    try:
        with open(os.path.join(top, config.version_file)) as f:
            m = re.search(r'__version__ = "([^"]+)"', f.read())
    except OSError:
        m = None
    return m.group(1) if m else None


def sweep(work_dir, older=DAY, now=None):
    """Remove update-* folders an install left behind in `work_dir` (the app
    quit during it): only ones older than `older` seconds, so a running
    install is kept. Symlinks are left alone."""
    now = now or time.time()
    try:
        names = os.listdir(work_dir)
    except OSError:
        return
    for n in names:
        p = os.path.join(work_dir, n)
        if not n.startswith("update-") or os.path.islink(p) or not os.path.isdir(p):
            continue
        try:
            if now - os.path.getmtime(p) >= older:
                shutil.rmtree(p, ignore_errors=True)
        except OSError:
            pass


def has_release_key(signers):
    """The signers file at `signers` (a path, or an UpdateConfig) has a key line."""
    if isinstance(signers, UpdateConfig):
        signers = signers.signers_file
    try:
        with open(signers) as f:
            return any(ln.strip() and not ln.lstrip().startswith("#") for ln in f)
    except OSError:
        return False


def verify_signature(path, sig_path, run, config):
    """UpdateError unless `sig_path` is the release key's signature of `path`."""
    signers = config.signers_file
    if not has_release_key(signers):
        raise UpdateError("This copy of the app has no release key to check updates with. "
                          "Update from the Release page instead.")
    exe = shutil.which("ssh-keygen")
    if not exe:
        raise UpdateError("Checking the release's signature needs ssh-keygen (OpenSSH, e.g. the "
                          "openssh or openssh-clients package). Install it, or update from the "
                          "Release page.")
    try:
        with open(path, "rb") as f:
            r = run([exe, "-Y", "verify", "-f", signers, "-I", config.signer, "-n", config.namespace,
                     "-s", sig_path], stdin=f, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise UpdateError(f"The release's signature couldn't be checked ({e}).") from e
    if r.returncode != 0:
        raise UpdateError("The download's signature doesn't match the release key, "
                          "so it wasn't installed.")


def install(release, config, get=None, run=None, work_dir=None):
    """Download, check and install `release` for this user. Returns the
    installer's last lines; raises UpdateError (the app as it was) on any
    failure."""
    if not (release.tarball_url and release.sha_url):
        raise UpdateError("This release has no download to install from.")
    if not release.newer(config.version):      # kit 0.8.3: never an older or the same one
        raise UpdateError(f"{release.version} isn't newer than the running {config.version}, "
                          "so it wasn't installed.")
    if not release.sig_url:
        raise UpdateError("This release isn't signed, so it can't be installed from here. "
                          "Update from the Release page instead.")
    get = get or getter(config)
    run = run or subprocess.run
    work = tempfile.mkdtemp(prefix="update-", dir=work_dir or config.cache_dir())
    try:
        tar = get(release.tarball_url)
        want = get(release.sha_url, 4096).decode("ascii", "replace").split()
        have = hashlib.sha256(tar).hexdigest()
        if not want or not re.fullmatch(r"[0-9a-f]{64}", want[0].lower()) or want[0].lower() != have:
            raise UpdateError("The download doesn't match its checksum, so it wasn't installed.")
        path = os.path.join(work, "release.tar.gz")
        with open(path, "wb") as f:
            f.write(tar)
        sig_path = os.path.join(work, "release.tar.gz.sig")
        with open(sig_path, "wb") as f:
            f.write(get(release.sig_url, 16384))
        verify_signature(path, sig_path, run, config)
        try:
            top = _unpack(path, os.path.join(work, "src"))
        except (tarfile.TarError, OSError) as e:
            raise UpdateError(f"The download couldn't be unpacked ({e}).") from e
        if (_version_in(top, config) != release.version
                or not os.path.isfile(os.path.join(top, "install.sh"))):
            raise UpdateError("The download isn't the release it says it is, so it wasn't installed.")
        try:
            r = run(["sh", os.path.join(top, "install.sh")], cwd=top, capture_output=True,
                    text=True, timeout=300)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise UpdateError(f"The installer didn't run ({e}).") from e
        if r.returncode != 0:
            tail = "\n".join((r.stderr or r.stdout or "").strip().splitlines()[-5:])
            raise UpdateError("The installer stopped" + (f":\n{tail}" if tail else "."))
        return "\n".join((r.stdout or "").strip().splitlines()[-4:])
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _updater_class():
    from PySide6.QtCore import QObject, QTimer, Signal

    class Updater(QObject):
        """Checks once a day while the user said yes, in a background thread.
        The settings are a mapping with "update_check" (None: not asked yet,
        True / False), "update_last" (seconds) and "update_skip" (a version).
        `fetch` and `do_install` are swapped for fakes in the tests, and
        `threaded=False` runs them in place."""
        checked = Signal(object, bool)     # Release (or None), manual
        failed = Signal(str, bool)         # message, manual
        installed = Signal(bool, str)      # ok, message
        state_changed = Signal()
        _done = Signal(object, object, bool)
        _install_done = Signal(bool, str)

        def __init__(self, config, settings, parent=None, fetch=None, do_install=None,
                     threaded=True):
            super().__init__(parent)
            self.config = config
            self.settings = settings
            self._fetch = fetch or (lambda: fetch_latest(self.config))
            self._install = do_install or (lambda release: install(release, self.config))
            self._threaded = threaded
            self.busy = False
            self.installing = False
            self.latest = None
            self.error = None
            self._timer = QTimer(self)
            self._timer.setInterval(3600 * 1000)        # looks hourly; checks daily
            self._timer.timeout.connect(self.maybe_check)
            self._done.connect(self._finish)
            self._install_done.connect(self._finish_install)

        # --- the user's choice ---------------------------------------------------
        @property
        def enabled(self):
            return self.settings["update_check"] is True

        @property
        def asked(self):
            return self.settings["update_check"] is not None

        def set_enabled(self, on):
            self.settings["update_check"] = bool(on)
            self.state_changed.emit()
            if on:
                self.maybe_check()

        def skip(self, version):
            self.settings["update_skip"] = version
            self.state_changed.emit()

        # --- checks --------------------------------------------------------------
        def start(self, delay_ms=15000):
            """The app's start: a first check soon, then hourly looks."""
            sweep(self.config.cache_dir())
            self._timer.start()
            QTimer.singleShot(delay_ms, self.maybe_check)

        def due(self, now=None):
            now = now or time.time()
            last = self.settings["update_last"] or 0
            return self.enabled and (now - last >= DAY or last > now)

        def maybe_check(self):
            if self.due():
                self.check()

        def check(self, manual=False):
            """Ask GitHub now. Never while the user said no."""
            if not self.enabled or self.busy:
                return False
            self.busy = True
            self.state_changed.emit()

            def work():
                try:
                    self._done.emit(self._fetch(), None, manual)
                except UpdateError as e:
                    self._done.emit(None, str(e), manual)
                except Exception as e:      # noqa: BLE001 - never take the app down
                    self._done.emit(None, f"The check failed ({e}).", manual)
            if self._threaded:
                threading.Thread(target=work, name="update-check", daemon=True).start()
            else:
                work()
            return True

        def _finish(self, release, error, manual):
            self.busy = False
            self.settings["update_last"] = time.time()
            self.error = error
            if release is not None:
                self.latest = release
            self.state_changed.emit()
            if error:
                self.failed.emit(error, manual)
            else:
                self.checked.emit(release, manual)

        def available(self):
            """The latest release when it's newer than this one."""
            r = self.latest
            return r if r and r.newer(self.config.version) else None

        def offer(self, release, manual):
            """Show this release to the user: newer, and not skipped (unless they asked)."""
            return bool(release and release.newer(self.config.version) and
                        (manual or release.version != self.settings["update_skip"]))

        # --- installing ----------------------------------------------------------
        def install(self, release):
            if self.installing:
                return
            self.installing = True
            self.state_changed.emit()

            def work():
                try:
                    self._install_done.emit(True, self._install(release))
                except UpdateError as e:
                    self._install_done.emit(False, str(e))
                except Exception as e:      # noqa: BLE001
                    self._install_done.emit(False, f"The update failed ({e}).")
            if self._threaded:
                threading.Thread(target=work, name="update-install", daemon=True).start()
            else:
                work()

        def _finish_install(self, ok, message):
            self.installing = False
            self.state_changed.emit()
            self.installed.emit(ok, message)

    return Updater


def __getattr__(name):
    """Updater(config, settings, parent=None, fetch=None, do_install=None,
    threaded=True): made on first use, so PySide6 loads only then."""
    if name == "Updater":
        cls = globals()["Updater"] = _updater_class()
        return cls
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
