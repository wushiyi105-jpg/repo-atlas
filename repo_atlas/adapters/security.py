"""BYOK encryption and model configuration fingerprints."""

from __future__ import annotations

import hashlib
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken


class SecretBox:
    def __init__(self, configured_key: str, data_dir: Path) -> None:
        key = configured_key.encode() if configured_key else b""
        if not key:
            path = data_dir / "secret.key"
            if path.exists():
                key = path.read_bytes().strip()
            else:
                key = Fernet.generate_key()
                path.write_bytes(key)
                try:
                    path.chmod(0o600)
                except OSError:
                    pass
        self._fernet = Fernet(key)

    def encrypt(self, value: str) -> str:
        if not value:
            return ""
        return self._fernet.encrypt(value.encode()).decode()

    def decrypt(self, value: str) -> str:
        if not value:
            return ""
        try:
            return self._fernet.decrypt(value.encode()).decode()
        except (InvalidToken, ValueError) as exc:
            raise ValueError("保存的 Key 无法解密，请重新填写") from exc

    @staticmethod
    def hint(value: str) -> str:
        if len(value) <= 8:
            return "••••"
        return f"{value[:3]}…{value[-4:]}"

    @staticmethod
    def fingerprint(base_url: str, model: str, encrypted_key: str) -> str:
        payload = f"{base_url.rstrip('/')}|{model}|{encrypted_key}".encode()
        return hashlib.sha256(payload).hexdigest()
