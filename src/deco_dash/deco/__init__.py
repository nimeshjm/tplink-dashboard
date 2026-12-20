"""TP-Link Deco XE75 Pro LuCI protocol helpers."""

from __future__ import annotations

from deco_dash.deco.crypto import (
    AES_KEY_LEN,
    RSA_512_CHUNK_SIZE,
    aes_cbc_decrypt_b64,
    aes_cbc_encrypt_b64,
    build_signature,
    compute_auth_hash,
    format_aes_key_string,
    generate_aes_key_iv,
    rsa_encrypt_pkcs1v15_hex,
)

__all__ = [
    "AES_KEY_LEN",
    "RSA_512_CHUNK_SIZE",
    "aes_cbc_decrypt_b64",
    "aes_cbc_encrypt_b64",
    "build_signature",
    "compute_auth_hash",
    "format_aes_key_string",
    "generate_aes_key_iv",
    "rsa_encrypt_pkcs1v15_hex",
]
