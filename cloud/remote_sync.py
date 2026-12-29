"""Encrypted GitHub Private Gist state sync for EcoTek Cloud (stdlib-only)."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

_DEFAULT_NAME_RE = re.compile(r"^học viên(?:\s+\d+)?$", re.IGNORECASE)
_SAFE_SESSION_FILE_RE = re.compile(r"^acc_[a-z0-9]{4,16}\.json$")
_PBKDF2_ITERS = 100_000


def _xor_ctr_stream(enc_key: bytes, nonce: bytes, data: bytes) -> bytes:
    """Encrypt/decrypt bytes using SHA-256 CTR keystream."""
    out = bytearray(len(data))
    offset = 0
    block_idx = 0
    total = len(data)
    while offset < total:
        keystream = hashlib.sha256(
            enc_key + nonce + block_idx.to_bytes(4, "big")
        ).digest()
        chunk_len = min(32, total - offset)
        for j in range(chunk_len):
            out[offset + j] = data[offset + j] ^ keystream[j]
        offset += chunk_len
        block_idx += 1
    return bytes(out)


def encrypt_state_blob(
    payload: dict[str, Any],
    secret: str,
    *,
    updated_at: Optional[int] = None,
    instance_id: str = "",
    bundle_digest: str = "",
) -> str:
    """Compress and Encrypt-then-MAC a state bundle dict into a JSON blob."""
    if not secret:
        raise ValueError("missing_sync_secret")
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256", str(secret).encode("utf-8"), salt, _PBKDF2_ITERS, dklen=64
    )
    enc_key, mac_key = dk[:32], dk[32:]
    nonce = secrets.token_bytes(16)
    raw_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )
    compressed = zlib.compress(raw_json, level=6)
    ct = _xor_ctr_stream(enc_key, nonce, compressed)
    mac = hmac.new(
        mac_key, b"ecotek_sync_v1" + salt + nonce + ct, hashlib.sha256
    ).digest()
    envelope: dict[str, Any] = {
        "v": 1,
        "salt": base64.b64encode(salt).decode("ascii"),
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "mac": base64.b64encode(mac).decode("ascii"),
        "ct": base64.b64encode(ct).decode("ascii"),
        "updated_at": int(time.time()) if updated_at is None else int(updated_at),
    }
    if instance_id:
        envelope["instance_id"] = str(instance_id)
    if bundle_digest:
        envelope["bundle_digest"] = str(bundle_digest)
    return json.dumps(envelope, ensure_ascii=False, separators=(",", ":"))


def decrypt_state_blob_with_meta(
    blob_text: str, secret: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Verify MAC, decrypt an encrypted state bundle JSON blob, and return (payload, meta)."""
    if not secret:
        raise ValueError("missing_sync_secret")
    envelope = json.loads(blob_text)
    if not isinstance(envelope, dict) or envelope.get("v") != 1:
        raise ValueError("unsupported_blob_version")
    salt = base64.b64decode(envelope["salt"])
    nonce = base64.b64decode(envelope["nonce"])
    mac = base64.b64decode(envelope["mac"])
    ct = base64.b64decode(envelope["ct"])

    dk = hashlib.pbkdf2_hmac(
        "sha256", str(secret).encode("utf-8"), salt, _PBKDF2_ITERS, dklen=64
    )
    enc_key, mac_key = dk[:32], dk[32:]
    expected_mac = hmac.new(
        mac_key, b"ecotek_sync_v1" + salt + nonce + ct, hashlib.sha256
    ).digest()
    if not hmac.compare_digest(expected_mac, mac):
        raise ValueError("invalid_mac_or_secret")

    compressed = _xor_ctr_stream(enc_key, nonce, ct)
    raw_json = zlib.decompress(compressed).decode("utf-8")
    parsed = json.loads(raw_json)
    if not isinstance(parsed, dict):
        raise ValueError("invalid_bundle_payload")
    meta: dict[str, Any] = {
        "updated_at": int(envelope.get("updated_at") or 0),
    }
    if envelope.get("instance_id"):
        meta["instance_id"] = str(envelope["instance_id"])
    if envelope.get("bundle_digest"):
        meta["bundle_digest"] = str(envelope["bundle_digest"])
    return parsed, meta


def decrypt_state_blob(blob_text: str, secret: str) -> dict[str, Any]:
    """Verify MAC and decrypt an encrypted state bundle JSON blob."""
    payload, _meta = decrypt_state_blob_with_meta(blob_text, secret)
    return payload


def is_placeholder_config(config_obj: dict[str, Any]) -> bool:
    """Return True when config has no real user accounts/CCCDs/notes."""
    if not isinstance(config_obj, dict):
        return True
    accounts = config_obj.get("accounts")
    if not isinstance(accounts, list) or not accounts:
        return True
    for acc in accounts:
        if not isinstance(acc, dict):
            continue
        cccd = re.sub(r"\D+", "", str(acc.get("cccd") or ""))
        note = str(acc.get("note") or "").strip()
        name = str(acc.get("name") or "").strip()
        if cccd or note or not _DEFAULT_NAME_RE.match(name):
            return False
    return True


def is_local_data_empty_default(data_dir: Path) -> bool:
    """Return True if local data_dir only holds fresh/default placeholder state."""
    cfg_path = data_dir / "config.json"
    if not cfg_path.exists():
        return True
    try:
        parsed_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    except Exception:
        return True
    if not is_placeholder_config(parsed_cfg):
        return False
    sessions_dir = data_dir / "sessions"
    if sessions_dir.exists():
        for p in sessions_dir.glob("*.json"):
            if p.is_file():
                return False
    return True


def collect_local_bundle(data_dir: Path) -> dict[str, Any]:
    """Collect config.json and active account session files into a portable dict."""
    cfg_path = data_dir / "config.json"
    config_dict: dict[str, Any] = {}
    if cfg_path.exists():
        try:
            parsed = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(parsed, dict):
                config_dict = parsed
        except Exception:
            config_dict = {}

    valid_session_names: set[str] = set()
    for acc in config_dict.get("accounts") or []:
        if isinstance(acc, dict):
            aid = re.sub(r"[^a-z0-9]", "", str(acc.get("id") or "").lower())[:16]
            if len(aid) >= 4:
                fname = f"acc_{aid}.json"
                if _SAFE_SESSION_FILE_RE.fullmatch(fname):
                    valid_session_names.add(fname)

    sessions_out: dict[str, Any] = {}
    sessions_dir = data_dir / "sessions"
    if sessions_dir.exists():
        for fname in sorted(valid_session_names):
            sf = sessions_dir / fname
            if not sf.is_file():
                continue
            try:
                parsed_sf = json.loads(sf.read_text(encoding="utf-8"))
                if isinstance(parsed_sf, dict) and "cookies" in parsed_sf:
                    sessions_out[fname] = parsed_sf
            except Exception:
                continue

    rot_path = data_dir / "rotation_state.json"
    rot_dict: Optional[dict[str, Any]] = None
    if rot_path.is_file():
        try:
            parsed_rot = json.loads(rot_path.read_text(encoding="utf-8"))
            if isinstance(parsed_rot, dict):
                rot_dict = parsed_rot
        except Exception:
            rot_dict = None

    bundle: dict[str, Any] = {
        "version": 1,
        "config": config_dict,
        "sessions": sessions_out,
    }
    if rot_dict is not None:
        bundle["rotation_state"] = rot_dict
    return bundle


def compute_bundle_digest(bundle: dict[str, Any]) -> str:
    """Deterministic SHA-256 hex digest of a state bundle (ignoring volatile timestamps/countdowns)."""
    norm: dict[str, Any] = dict(bundle) if isinstance(bundle, dict) else {}
    rot_raw = norm.get("rotation_state")
    if isinstance(rot_raw, dict):
        rot_norm = dict(rot_raw)
        rot_norm.pop("saved_at", None)
        students_raw = rot_norm.get("students")
        if isinstance(students_raw, dict):
            students_norm: dict[str, Any] = {}
            for k, v in students_raw.items():
                if isinstance(v, dict):
                    v_norm = dict(v)
                    v_norm.pop("remaining_sec", None)
                    students_norm[k] = v_norm
                else:
                    students_norm[k] = v
            rot_norm["students"] = students_norm
        norm["rotation_state"] = rot_norm
    canonical = json.dumps(
        norm, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _atomic_write_text(target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(
        dir=str(target.parent), prefix=f".{target.stem}_", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, target)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def apply_remote_bundle(data_dir: Path, bundle: dict[str, Any]) -> bool:
    """Validate and atomically write a decrypted remote bundle to data_dir."""
    if not isinstance(bundle, dict):
        raise ValueError("invalid_bundle")
    cfg = bundle.get("config")
    if not isinstance(cfg, dict):
        raise ValueError("invalid_bundle_config")
    accounts = cfg.get("accounts")
    if not isinstance(accounts, list) or not accounts:
        raise ValueError("empty_bundle_accounts")

    data_dir.mkdir(parents=True, exist_ok=True)
    _atomic_write_text(
        data_dir / "config.json",
        json.dumps(cfg, ensure_ascii=False, indent=2),
    )

    sessions_dir = data_dir / "sessions"
    sessions_dir.mkdir(parents=True, exist_ok=True)
    raw_sessions = bundle.get("sessions")
    if isinstance(raw_sessions, dict):
        incoming_session_names: set[str] = set()
        for fname, state_obj in raw_sessions.items():
            if not isinstance(fname, str) or not _SAFE_SESSION_FILE_RE.fullmatch(fname):
                continue
            if not isinstance(state_obj, dict) or "cookies" not in state_obj:
                continue
            target = (sessions_dir / fname).resolve()
            if target.parent != sessions_dir.resolve():
                continue
            _atomic_write_text(
                target, json.dumps(state_obj, ensure_ascii=False)
            )
            incoming_session_names.add(fname)
        for existing in list(sessions_dir.iterdir()):
            if (
                existing.is_file()
                and _SAFE_SESSION_FILE_RE.fullmatch(existing.name)
                and existing.name not in incoming_session_names
            ):
                try:
                    existing.unlink()
                except OSError:
                    pass
    rot_state = bundle.get("rotation_state")
    if isinstance(rot_state, dict):
        _atomic_write_text(
            data_dir / "rotation_state.json",
            json.dumps(rot_state, ensure_ascii=False, indent=2),
        )
    return True


def _subprocess_no_window_kwargs() -> dict[str, Any]:
    if os.name != "nt":
        return {}
    flags = int(getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return {"creationflags": flags} if flags else {}


class RemoteStateSync:
    """Optional encrypted remote persistence (GitLab Git state branch, GitLab Snippet, or GitHub Gist)."""

    def __init__(
        self,
        data_dir: Path | str,
        github_token: str = "",
        gist_id: str = "",
        filename: str = "ecotek_cloud_state.enc.json",
        secret: str = "",
        min_push_interval_sec: float = 20.0,
        gitlab_token: str = "",
        gitlab_repo: str = "",
        gitlab_branch: str = "ecotek-state",
        gitlab_snippet_id: str = "",
    ) -> None:
        self.data_dir = Path(data_dir)
        self.github_token = str(github_token or "").strip()
        self.gist_id = str(gist_id or "").strip()
        self.gitlab_token = str(gitlab_token or "").strip()
        self.gitlab_repo = str(gitlab_repo or "").strip()
        self.gitlab_branch = str(gitlab_branch or "ecotek-state").strip() or "ecotek-state"
        self.gitlab_snippet_id = str(gitlab_snippet_id or "").strip()
        self.filename = str(filename or "ecotek_cloud_state.enc.json").strip() or "ecotek_cloud_state.enc.json"
        self.secret = str(secret or "").strip()
        self.min_push_interval_sec = float(min_push_interval_sec)

        if self.gitlab_token and self.gitlab_repo:
            self.backend = "gitlab_git"
        elif self.gitlab_token and self.gitlab_snippet_id:
            self.backend = "gitlab_snippet"
        elif self.github_token and self.gist_id:
            self.backend = "github_gist"
        else:
            self.backend = ""

        self.enabled: bool = bool(self.backend and self.secret)
        self.status: str = "idle" if self.enabled else "disabled"
        self.last_sync_at: int = 0
        self.last_error: str = ""
        self._last_digest: str = ""
        self._last_push_mono: float = 0.0
        self._dirty: bool = False
        self._lock = asyncio.Lock()

    @classmethod
    def from_env(cls, data_dir: Path | str, secret: str = "") -> RemoteStateSync:
        gh_tok = os.environ.get("ECOTEK_SYNC_GITHUB_TOKEN", "").strip()
        gist_id = os.environ.get("ECOTEK_SYNC_GIST_ID", "").strip()
        gl_tok = os.environ.get("ECOTEK_SYNC_GITLAB_TOKEN", "").strip()
        gl_repo = os.environ.get("ECOTEK_SYNC_GITLAB_REPO", "").strip()
        gl_branch = (
            os.environ.get("ECOTEK_SYNC_GITLAB_BRANCH", "").strip()
            or "ecotek-state"
        )
        gl_snippet = os.environ.get("ECOTEK_SYNC_GITLAB_SNIPPET_ID", "").strip()
        filename = (
            os.environ.get("ECOTEK_SYNC_FILENAME", "").strip()
            or "ecotek_cloud_state.enc.json"
        )
        eff_secret = (
            os.environ.get("ECOTEK_SYNC_SECRET", "").strip()
            or str(secret or "").strip()
            or os.environ.get("ECOTEK_ACCESS_TOKEN", "").strip()
        )
        if bool(gh_tok) != bool(gist_id):
            logger.warning(
                "RemoteStateSync GitHub Gist disabled: both ECOTEK_SYNC_GITHUB_TOKEN and ECOTEK_SYNC_GIST_ID must be set."
            )
        if gl_tok and not (gl_repo or gl_snippet):
            logger.warning(
                "RemoteStateSync GitLab disabled: set ECOTEK_SYNC_GITLAB_REPO or ECOTEK_SYNC_GITLAB_SNIPPET_ID."
            )
        return cls(
            data_dir=data_dir,
            github_token=gh_tok,
            gist_id=gist_id,
            filename=filename,
            secret=eff_secret,
            gitlab_token=gl_tok,
            gitlab_repo=gl_repo,
            gitlab_branch=gl_branch,
            gitlab_snippet_id=gl_snippet,
        )

    def _sanitize_secret(self, text: str) -> str:
        out = str(text or "")
        for tok in (self.gitlab_token, self.github_token, self.secret):
            if tok and len(tok) >= 4:
                out = out.replace(tok, "***")
        return out

    def mark_dirty(self) -> None:
        self._dirty = True

    def _github_headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.github_token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "EcoTek-Cloud-Sync",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def _http_fetch_gist(self) -> Optional[str]:
        url = f"https://api.github.com/gists/{self.gist_id}"
        req = urllib.request.Request(url, headers=self._github_headers(), method="GET")
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        files = data.get("files") or {}
        entry = files.get(self.filename)
        if not isinstance(entry, dict):
            return None
        if entry.get("truncated") and entry.get("raw_url"):
            raw_req = urllib.request.Request(
                str(entry["raw_url"]), headers=self._github_headers(), method="GET"
            )
            with urllib.request.urlopen(raw_req, timeout=15) as raw_resp:
                return raw_resp.read().decode("utf-8")
        content = entry.get("content")
        return str(content) if content is not None else None

    def _http_patch_gist(self, content: str) -> None:
        url = f"https://api.github.com/gists/{self.gist_id}"
        payload = json.dumps(
            {"files": {self.filename: {"content": content}}}, ensure_ascii=False
        ).encode("utf-8")
        headers = self._github_headers()
        headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=payload, headers=headers, method="PATCH")
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp.read()

    def _gitlab_headers(self) -> dict[str, str]:
        return {
            "PRIVATE-TOKEN": self.gitlab_token,
            "User-Agent": "EcoTek-Cloud-Sync",
        }

    def _http_fetch_gitlab_snippet(self) -> Optional[str]:
        url = (
            f"https://gitlab.com/api/v4/snippets/{self.gitlab_snippet_id}"
            f"/files/main/{self.filename}/raw"
        )
        req = urllib.request.Request(url, headers=self._gitlab_headers(), method="GET")
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            raise

    def _http_push_gitlab_snippet(self, content: str) -> None:
        url = f"https://gitlab.com/api/v4/snippets/{self.gitlab_snippet_id}"
        headers = self._gitlab_headers()
        headers["Content-Type"] = "application/json"
        for action in ("update", "create"):
            payload = json.dumps(
                {
                    "files": [
                        {
                            "action": action,
                            "file_path": self.filename,
                            "content": content,
                        }
                    ]
                },
                ensure_ascii=False,
            ).encode("utf-8")
            req = urllib.request.Request(url, data=payload, headers=headers, method="PUT")
            try:
                with urllib.request.urlopen(req, timeout=15) as resp:
                    resp.read()
                return
            except urllib.error.HTTPError as exc:
                if action == "update" and exc.code == 400:
                    continue
                raise

    def _gitlab_git_remote_url(self) -> str:
        repo = self.gitlab_repo
        if repo.startswith(("https://", "http://")):
            scheme, rest = repo.split("://", 1)
            if "@" not in rest.split("/", 1)[0]:
                return f"{scheme}://oauth2:{self.gitlab_token}@{rest}"
        return repo

    def _git_fetch_blob(self) -> Optional[str]:
        remote_url = self._gitlab_git_remote_url()
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
        no_win = _subprocess_no_window_kwargs()
        with tempfile.TemporaryDirectory(prefix="ecotek_git_pull_") as td:
            subprocess.run(
                ["git", "init", "-q"],
                cwd=td,
                env=env,
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
                **no_win,
            )
            res = subprocess.run(
                [
                    "git",
                    "-c",
                    "credential.helper=",
                    "fetch",
                    "--depth=1",
                    remote_url,
                    f"refs/heads/{self.gitlab_branch}:refs/remotes/origin/{self.gitlab_branch}",
                ],
                cwd=td,
                env=env,
                capture_output=True,
                text=True,
                timeout=25,
                **no_win,
            )
            if res.returncode != 0:
                err_low = (res.stderr or res.stdout or "").lower()
                if (
                    "couldn't find remote ref" in err_low
                    or "does not exist" in err_low
                    or "remote ref" in err_low
                ):
                    return None
                raise RuntimeError(self._sanitize_secret((res.stderr or res.stdout).strip()))
            show = subprocess.run(
                ["git", "show", f"refs/remotes/origin/{self.gitlab_branch}:{self.filename}"],
                cwd=td,
                env=env,
                capture_output=True,
                text=True,
                timeout=10,
                **no_win,
            )
            if show.returncode != 0:
                return None
            return show.stdout

    def _git_push_blob(self, content: str) -> None:
        remote_url = self._gitlab_git_remote_url()
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
        no_win = _subprocess_no_window_kwargs()
        with tempfile.TemporaryDirectory(prefix="ecotek_git_push_") as td:
            (Path(td) / self.filename).write_text(content, encoding="utf-8")
            cmds = [
                ["git", "init", "-q"],
                ["git", "config", "user.name", "EcoTek-Cloud-Sync"],
                ["git", "config", "user.email", "sync@ecotek.local"],
                ["git", "checkout", "--orphan", self.gitlab_branch],
                ["git", "add", self.filename],
                ["git", "commit", "-q", "-m", "Update encrypted cloud state"],
                [
                    "git",
                    "-c",
                    "credential.helper=",
                    "push",
                    "--force",
                    remote_url,
                    f"HEAD:refs/heads/{self.gitlab_branch}",
                ],
            ]
            for cmd in cmds:
                res = subprocess.run(
                    cmd,
                    cwd=td,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=25,
                    **no_win,
                )
                if res.returncode != 0:
                    raise RuntimeError(
                        self._sanitize_secret((res.stderr or res.stdout or "git_error").strip())
                    )

    def _fetch_remote_blob(self) -> Optional[str]:
        if self.backend == "gitlab_git":
            return self._git_fetch_blob()
        if self.backend == "gitlab_snippet":
            return self._http_fetch_gitlab_snippet()
        return self._http_fetch_gist()

    def _push_remote_blob(self, content: str) -> None:
        if self.backend == "gitlab_git":
            self._git_push_blob(content)
            return
        if self.backend == "gitlab_snippet":
            self._http_push_gitlab_snippet(content)
            return
        self._http_patch_gist(content)

    def _sync_meta_path(self) -> Path:
        return self.data_dir / ".sync_meta.json"

    def _read_sync_meta(self) -> dict[str, Any]:
        meta_path = self._sync_meta_path()
        if not meta_path.is_file():
            return {"updated_at": 0, "digest": ""}
        try:
            parsed = json.loads(meta_path.read_text(encoding="utf-8"))
            if isinstance(parsed, dict):
                return {
                    "updated_at": int(parsed.get("updated_at") or 0),
                    "digest": str(parsed.get("digest") or ""),
                }
        except Exception:
            pass
        return {"updated_at": 0, "digest": ""}

    def _write_sync_meta(self, updated_at: int, digest: str) -> None:
        try:
            _atomic_write_text(
                self._sync_meta_path(),
                json.dumps(
                    {"updated_at": int(updated_at), "digest": str(digest)},
                    ensure_ascii=False,
                    separators=(",", ":"),
                ),
            )
        except Exception as exc:
            logger.debug("RemoteStateSync failed to write .sync_meta.json: %s", exc)

    async def pull_if_needed(self, force: bool = False) -> dict[str, Any]:
        if not self.enabled:
            return {"ok": False, "restored": False, "skipped": True, "reason": "disabled"}

        async with self._lock:
            try:
                blob_text = await asyncio.to_thread(self._fetch_remote_blob)
                if not blob_text or not str(blob_text).strip():
                    return {
                        "ok": True,
                        "restored": False,
                        "skipped": True,
                        "reason": "remote_empty",
                    }
                bundle, meta = decrypt_state_blob_with_meta(blob_text, self.secret)
                remote_updated_at = int(meta.get("updated_at") or 0)
                if is_placeholder_config(bundle.get("config") or {}):
                    return {
                        "ok": True,
                        "restored": False,
                        "skipped": True,
                        "reason": "remote_placeholder",
                        "remote_updated_at": remote_updated_at,
                    }

                local_meta = self._read_sync_meta()
                local_updated_at = int(local_meta.get("updated_at") or 0)
                local_empty = is_local_data_empty_default(self.data_dir)
                should_apply = bool(
                    force or local_empty or (remote_updated_at > local_updated_at)
                )
                if not should_apply:
                    self._last_digest = compute_bundle_digest(
                        collect_local_bundle(self.data_dir)
                    )
                    return {
                        "ok": True,
                        "restored": False,
                        "skipped": True,
                        "reason": "local_up_to_date",
                        "remote_updated_at": remote_updated_at,
                        "local_updated_at": local_updated_at,
                    }

                apply_remote_bundle(self.data_dir, bundle)
                applied_digest = compute_bundle_digest(
                    collect_local_bundle(self.data_dir)
                )
                eff_ts = remote_updated_at if remote_updated_at > 0 else int(time.time())
                self._write_sync_meta(eff_ts, applied_digest)
                self._last_digest = applied_digest
                self._dirty = False
                self.status = "restored"
                self.last_sync_at = int(time.time())
                self.last_error = ""
                logger.info(
                    "Restored encrypted Cloud state from %s (remote_updated_at=%d, local_updated_at=%d)",
                    self.backend or "remote",
                    remote_updated_at,
                    local_updated_at,
                )
                return {
                    "ok": True,
                    "restored": True,
                    "skipped": False,
                    "remote_updated_at": remote_updated_at,
                    "local_updated_at": local_updated_at,
                }
            except Exception as exc:
                self.status = "error"
                self.last_error = self._sanitize_secret(str(exc))[:140]
                logger.warning("RemoteStateSync pull failed: %s", self.last_error)
                return {"ok": False, "restored": False, "error": self.last_error}

    async def push_if_changed(self, force: bool = False) -> dict[str, Any]:
        if not self.enabled:
            return {"ok": False, "pushed": False, "skipped": True, "reason": "disabled"}

        async with self._lock:
            if not force and not self._dirty and self._last_digest:
                return {"ok": True, "pushed": False, "skipped": True, "reason": "clean"}
            if (
                not force
                and (time.monotonic() - self._last_push_mono) < self.min_push_interval_sec
            ):
                return {"ok": True, "pushed": False, "skipped": True, "reason": "debounced"}
            if not force and is_local_data_empty_default(self.data_dir):
                return {
                    "ok": True,
                    "pushed": False,
                    "skipped": True,
                    "reason": "placeholder_guard",
                }
            try:
                bundle = collect_local_bundle(self.data_dir)
                digest = compute_bundle_digest(bundle)
                if not force and digest == self._last_digest:
                    self._dirty = False
                    return {
                        "ok": True,
                        "pushed": False,
                        "skipped": True,
                        "reason": "unchanged",
                    }
                push_ts = int(time.time())
                blob_text = encrypt_state_blob(
                    bundle,
                    self.secret,
                    updated_at=push_ts,
                    bundle_digest=digest,
                )
                await asyncio.to_thread(self._push_remote_blob, blob_text)
                self._write_sync_meta(push_ts, digest)
                self._last_digest = digest
                self._last_push_mono = time.monotonic()
                self._dirty = False
                self.status = "synced"
                self.last_sync_at = push_ts
                self.last_error = ""
                logger.info("Synced encrypted Cloud state to %s", self.backend or "remote")
                return {
                    "ok": True,
                    "pushed": True,
                    "skipped": False,
                    "updated_at": push_ts,
                    "digest": digest,
                }
            except Exception as exc:
                self.status = "error"
                self.last_error = self._sanitize_secret(str(exc))[:140]
                logger.warning("RemoteStateSync push failed: %s", self.last_error)
                return {"ok": False, "pushed": False, "error": self.last_error}
