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
from deco_dash.deco.models import (
    ConnectedClient,
    DecoPollResult,
    MeshNode,
    RouterMetrics,
    SignalBackhaul,
    decode_deco_text,
    normalize_mac,
    normalize_percent,
    parse_signal_and_backhaul,
)

__all__ = [
    "AES_KEY_LEN",
    "RSA_512_CHUNK_SIZE",
    "ConnectedClient",
    "DecoPollResult",
    "MeshNode",
    "RouterMetrics",
    "SignalBackhaul",
    "aes_cbc_decrypt_b64",
    "aes_cbc_encrypt_b64",
    "build_signature",
    "compute_auth_hash",
    "decode_deco_text",
    "format_aes_key_string",
    "generate_aes_key_iv",
    "normalize_mac",
    "normalize_percent",
    "parse_signal_and_backhaul",
    "rsa_encrypt_pkcs1v15_hex",
]
