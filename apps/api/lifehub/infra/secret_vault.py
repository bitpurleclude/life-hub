# -*- coding: utf-8 -*-
"""全渠道账单静态加密密码簿与一次性解密快照信封加密（AES-256-GCM）。

安全边界：
- 密钥来自环境变量 LIFEHUB_VAULT_MASTER_KEY；未显式设置时在真实模式运行目录生成 0600 权限的 .vault.key（绝不进 git）；
- 演示模式使用进程内临时随机密钥，不落盘；
- 数据库与快照中仅存认证密文（12B nonce + ciphertext + 16B GCM tag），永不落明文密码。
"""
from __future__ import annotations

import base64
import hashlib
import os
import secrets
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_NONCE_BYTES = 12


class SecretVaultError(RuntimeError):
    """密码簿加解密失败异常（密钥不匹配或密文损坏）。"""


def generate_master_key() -> str:
    """生成 32 字节 URL-safe Base64 主密钥，供写入 LIFEHUB_VAULT_MASTER_KEY。"""
    return secrets.token_urlsafe(32)


def _derive_aes_key(raw_secret: str | bytes) -> bytes:
    raw = raw_secret.encode("utf-8") if isinstance(raw_secret, str) else bytes(raw_secret)
    if not raw:
        raise SecretVaultError("主密钥为空")
    return hashlib.sha256(raw).digest()


def resolve_vault_key(
    explicit_key: str | None,
    *,
    key_file: Path | None = None,
) -> bytes:
    """按优先级解析 256-bit AES 主密钥：显式环境变量 > 运行目录 0600 密钥文件 > 内存随机密钥。"""
    cleaned = (explicit_key or "").strip()
    if cleaned:
        return _derive_aes_key(cleaned)
    if key_file is not None:
        if key_file.is_file():
            content = key_file.read_text(encoding="utf-8").strip()
            if content:
                return _derive_aes_key(content)
        key_file.parent.mkdir(parents=True, exist_ok=True)
        generated = generate_master_key()
        key_file.write_text(generated + "\n", encoding="utf-8")
        try:
            os.chmod(key_file, 0o600)
        except OSError:
            pass
        return _derive_aes_key(generated)
    return _derive_aes_key(secrets.token_bytes(32))


class SecretVault:
    """AES-256-GCM 认证加密器，用于加密常用账单密码与一次性解密文件信封快照。"""

    def __init__(self, key: bytes):
        if len(key) != 32:
            key = _derive_aes_key(key)
        self._aesgcm = AESGCM(key)

    @classmethod
    def from_settings(cls, explicit_key: str | None, *, key_file: Path | None = None) -> "SecretVault":
        return cls(resolve_vault_key(explicit_key, key_file=key_file))

    def encrypt_bytes(self, plaintext: bytes, *, aad: str = "") -> bytes:
        nonce = secrets.token_bytes(_NONCE_BYTES)
        aad_bytes = aad.encode("utf-8") if aad else None
        ct = self._aesgcm.encrypt(nonce, plaintext, aad_bytes)
        return nonce + ct

    def decrypt_bytes(self, blob: bytes, *, aad: str = "") -> bytes:
        if len(blob) <= _NONCE_BYTES + 16:
            raise SecretVaultError("密文长度不合法")
        nonce = blob[:_NONCE_BYTES]
        ct = blob[_NONCE_BYTES:]
        aad_bytes = aad.encode("utf-8") if aad else None
        try:
            return self._aesgcm.decrypt(nonce, ct, aad_bytes)
        except InvalidTag as exc:
            raise SecretVaultError("解密失败：主密钥不匹配或密文已损坏") from exc

    def encrypt_text(self, plaintext: str, *, aad: str = "") -> str:
        blob = self.encrypt_bytes(plaintext.encode("utf-8"), aad=aad)
        return base64.b64encode(blob).decode("ascii")

    def decrypt_text(self, token_b64: str, *, aad: str = "") -> str:
        try:
            blob = base64.b64decode(token_b64.encode("ascii"))
        except Exception as exc:
            raise SecretVaultError("密文 Base64 格式错误") from exc
        raw = self.decrypt_bytes(blob, aad=aad)
        return raw.decode("utf-8")
