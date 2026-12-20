"""RSA PKCS#1 v1.5 and AES-128-CBC primitives for the TP-Link Deco LuCI protocol."""

from __future__ import annotations

import base64
import hashlib
import secrets
import string

from cryptography.hazmat.primitives import padding as sym_padding
from cryptography.hazmat.primitives.asymmetric import padding as asym_padding
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

AES_KEY_LEN, AES_BLOCK_BITS, RSA_PKCS1_OVERHEAD, RSA_512_CHUNK_SIZE = 16, 128, 11, 53


def generate_aes_key_iv() -> tuple[str, str]:
    """Generate a random 16-digit ASCII AES-128 key and IV pair."""
    k, i = ("".join(secrets.choice(string.digits) for _ in range(AES_KEY_LEN)) for _ in "ki")
    return k, i


def _to_aes_bytes(value: str | bytes, label: str) -> bytes:
    try:
        raw = value.encode("ascii") if isinstance(value, str) else value
    except UnicodeEncodeError as exc:
        raise ValueError(f"AES {label} must contain only ASCII characters") from exc
    if len(raw) != AES_KEY_LEN:
        raise ValueError(f"AES {label} must be {AES_KEY_LEN} bytes")
    return raw


def format_aes_key_string(key: str, iv: str) -> str:
    """Format validated 16-byte ASCII key and IV as a Deco signature prefix."""
    if not isinstance(key, str) or not isinstance(iv, str):
        raise ValueError("AES key and iv must be strings")
    _to_aes_bytes(key, "key")
    _to_aes_bytes(iv, "iv")
    return f"k={key}&i={iv}"


def rsa_encrypt_pkcs1v15_hex(
    plaintext: str | bytes, n_hex: str, e_hex: str, chunk_size: int | None = None
) -> str:
    """Encrypt UTF-8 text or bytes with RSA PKCS#1 v1.5 and return lowercase hex blocks."""
    n, e = int(n_hex.strip(), 16), int(e_hex.strip(), 16)
    if n <= 0 or e < 3 or e % 2 == 0:
        raise ValueError("Invalid RSA modulus or public exponent")
    key_bytes = (n.bit_length() + 7) // 8
    max_chunk = key_bytes - RSA_PKCS1_OVERHEAD
    if max_chunk < 1:
        raise ValueError("RSA modulus is too small for PKCS#1 v1.5 padding")
    step = max_chunk if chunk_size is None else chunk_size
    if isinstance(step, bool) or step < 1 or step > max_chunk:
        raise ValueError(f"RSA chunk_size must be between 1 and {max_chunk}")
    pub = rsa.RSAPublicNumbers(e, n).public_key()
    raw = plaintext.encode("utf-8") if isinstance(plaintext, str) else plaintext
    chunks = [raw[i : i + step] for i in range(0, len(raw), step)] or [b""]
    return "".join(pub.encrypt(chunk, asym_padding.PKCS1v15()).hex() for chunk in chunks)


def aes_cbc_encrypt_b64(plaintext: str | bytes, key: str | bytes, iv: str | bytes) -> str:
    """Encrypt UTF-8 text or bytes using AES-128-CBC with PKCS7 padding as Base64."""
    key_b, iv_b = _to_aes_bytes(key, "key"), _to_aes_bytes(iv, "iv")
    raw = plaintext.encode("utf-8") if isinstance(plaintext, str) else plaintext
    padder = sym_padding.PKCS7(AES_BLOCK_BITS).padder()
    padded = padder.update(raw) + padder.finalize()
    enc = Cipher(algorithms.AES(key_b), modes.CBC(iv_b)).encryptor()
    return base64.b64encode(enc.update(padded) + enc.finalize()).decode("ascii")


def aes_cbc_decrypt_b64(ciphertext_b64: str, key: str | bytes, iv: str | bytes) -> str:
    """Decrypt a Base64 AES-128-CBC PKCS7-padded ciphertext into UTF-8 text."""
    key_b, iv_b = _to_aes_bytes(key, "key"), _to_aes_bytes(iv, "iv")
    ct = base64.b64decode(ciphertext_b64.strip(), validate=True)
    if not ct or len(ct) % AES_KEY_LEN != 0:
        raise ValueError("Ciphertext length must be a positive multiple of 16 bytes")
    dec = Cipher(algorithms.AES(key_b), modes.CBC(iv_b)).decryptor()
    padded = dec.update(ct) + dec.finalize()
    unpadder = sym_padding.PKCS7(AES_BLOCK_BITS).unpadder()
    try:
        return (unpadder.update(padded) + unpadder.finalize()).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("Decrypted payload is not valid UTF-8") from exc


def compute_auth_hash(password: str, username: str = "admin") -> str:
    """Return lowercase MD5(username + password) hex required by Deco LuCI protocol."""
    return hashlib.md5(f"{username}{password}".encode(), usedforsecurity=False).hexdigest()


def build_signature(
    hash_hex: str, seq: int, data_len: int, aes_key_string: str | None = None
) -> str:
    """Build the plaintext Deco LuCI request signature string."""
    if not hash_hex or any(ch.isspace() for ch in hash_hex):
        raise ValueError("hash_hex must be non-empty without whitespace")
    if isinstance(seq, bool) or isinstance(data_len, bool) or data_len < 0:
        raise ValueError("seq and data_len must be integers with data_len >= 0")
    suffix = f"h={hash_hex}&s={seq + data_len}"
    if aes_key_string is None:
        return suffix
    if not aes_key_string.startswith("k=") or "&i=" not in aes_key_string:
        raise ValueError("aes_key_string must start with 'k=' and contain '&i='")
    return f"{aes_key_string}&{suffix}"
