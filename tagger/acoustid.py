"""Identifica grabaciones por el audio con Chromaprint y AcoustID."""

import hashlib
import json
import os
import shutil
import subprocess
import threading
import time
import uuid
from functools import lru_cache
from pathlib import Path

import requests

from .deezer import duration_tolerance

ENDPOINT = "https://api.acoustid.org/v2/lookup"
MIN_SCORE = 0.90
MIN_ADVANTAGE = 0.05


def _recording_id(results, duration):
    scores = {}
    for result in results:
        score = result.get("score")
        if not isinstance(score, (int, float)) or not 0 < score <= 1:
            continue
        for recording in result.get("recordings") or []:
            length = recording.get("duration")
            if (isinstance(length, (int, float)) and length > 0
                    and abs(length - duration) > duration_tolerance(duration)):
                continue
            try:
                recording_id = str(uuid.UUID(recording.get("id") or ""))
            except (ValueError, TypeError, AttributeError):
                continue
            scores[recording_id] = max(score, scores.get(recording_id, 0))
    ranked = sorted(scores.items(), key=lambda pair: pair[1], reverse=True)
    if not ranked or ranked[0][1] < MIN_SCORE:
        return None
    if len(ranked) > 1 and ranked[0][1] - ranked[1][1] < MIN_ADVANTAGE:
        return None
    return ranked[0][0]


class AcoustIDClient:
    def __init__(self, key, executable, user_key=""):
        self.key = key
        self.user_key = user_key
        self.executable = executable
        self._lock = threading.Lock()
        self._last_request = 0.0
        self._retry_at = 0.0
        self._matches = {}
        self._session = requests.Session()

    @classmethod
    def configured(cls):
        key = os.environ.get("ACOUSTID_API_KEY", "").strip()
        configured_path = os.environ.get("FPCALC", "").strip()
        executable = shutil.which(configured_path or "fpcalc")
        if not executable and not configured_path:
            bundled = Path(__file__).resolve().parent.parent / "bin" / "fpcalc.exe"
            if bundled.is_file():
                executable = str(bundled)
        user_key = os.environ.get("ACOUSTID_USER_KEY", "").strip()
        return cls(key, executable, user_key) if key and executable else None

    @lru_cache(maxsize=128)
    def _fingerprint(self, path, size, modified):
        try:
            process = subprocess.run(
                [self.executable, "-json", str(path.resolve())],
                capture_output=True, timeout=60, check=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            data = json.loads(process.stdout)
            duration = round(float(data["duration"]))
            fingerprint = data["fingerprint"]
        except (OSError, subprocess.SubprocessError, ValueError, TypeError,
                KeyError, OverflowError):
            return None
        if duration > 0 and isinstance(fingerprint, str) and fingerprint:
            return duration, fingerprint
        return None

    def lookup(self, path):
        try:
            stat = path.stat()
        except OSError:
            return None
        audio = self._fingerprint(path, stat.st_size, stat.st_mtime_ns)
        if audio is None:
            return None
        duration, fingerprint = audio
        cache_key = (duration, hashlib.sha256(fingerprint.encode()).digest())
        with self._lock:
            if cache_key in self._matches:
                return self._matches[cache_key]
            if time.monotonic() < self._retry_at:
                return None
            time.sleep(max(0, 0.35 - (time.monotonic() - self._last_request)))
            self._last_request = time.monotonic()
            try:
                headers = {"Acoustid-App-Key": self.key}
                if self.user_key:
                    headers["Acoustid-User-Key"] = self.user_key
                response = self._session.post(ENDPOINT, headers=headers, data={
                    "format": "json", "meta": "recordings",
                    "duration": duration, "fingerprint": fingerprint,
                }, timeout=12, allow_redirects=False)
                response.raise_for_status()
                payload = response.json()
                if payload.get("status") != "ok":
                    self._retry_at = time.monotonic() + 60
                    return None
                match = _recording_id(payload.get("results") or [], duration)
            except (requests.RequestException, ValueError, TypeError, AttributeError):
                self._retry_at = time.monotonic() + 30
                return None
            self._matches[cache_key] = match
            return match

    def close(self):
        self._fingerprint.cache_clear()
        self._session.close()
