"""Unit tests for TP-Link Deco LuCI RSA and AES-128-CBC crypto primitives."""

from __future__ import annotations

import base64
import hashlib
from typing import cast

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.asymmetric.padding import PKCS1v15

from deco_dash import deco


def _is_probable_prime(n: int) -> bool:
    d, r = n - 1, 0
    while d % 2 == 0:
        d, r = d // 2, r + 1
    for a in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
        x = pow(a, d, n)
        if x not in (1, n - 1) and not any((x := pow(x, 2, n)) == n - 1 for _ in range(r - 1)):
            return False
    return True


def _make_512bit_rsa_key() -> rsa.RSAPrivateKey:
    """Build a deterministic 512-bit key (cryptography rejects generate_private_key <1024)."""
    e, primes = 65537, []
    for c in ((1 << 255) + 1, (1 << 255) + (1 << 254) + 1):
        while not _is_probable_prime(c):
            c += 2
        primes.append(c)
    p, q = primes
    d, pk = pow(e, -1, (p - 1) * (q - 1)), rsa.RSAPublicNumbers(e, p * q)
    return rsa.RSAPrivateNumbers(p, q, d, d % (p - 1), d % (q - 1), pow(q, -1, p), pk).private_key()


def _decrypt_hex_blocks(priv: rsa.RSAPrivateKey, ct_hex: str, sz: int) -> bytes:
    raw = bytes.fromhex(ct_hex)
    assert len(raw) % sz == 0
    return b"".join(priv.decrypt(raw[i : i + sz], PKCS1v15()) for i in range(0, len(raw), sz))


def test_generate_aes_key_iv_format_and_randomness() -> None:
    k1, i1 = deco.generate_aes_key_iv()
    k2, i2 = deco.generate_aes_key_iv()
    for val in (k1, i1, k2, i2):
        assert len(val) == deco.AES_KEY_LEN and val.isascii() and val.isdigit()
    assert k1 != i1 and (k1, i1) != (k2, i2)
    assert deco.format_aes_key_string(k1, i1) == f"k={k1}&i={i1}"
    for bad_k, bad_i in [("123", i1), (k1, "é" * 16), (cast("str", b"0" * 16), i1)]:
        with pytest.raises(ValueError):
            deco.format_aes_key_string(bad_k, bad_i)


def test_rsa_1024_password_encrypt_roundtrip() -> None:
    priv = rsa.generate_private_key(65537, 1024)  # noqa: S505
    nums = priv.public_key().public_numbers()
    n_hex, e_hex = format(nums.n, "x"), format(nums.e, "x")
    for sample in ("example-passphrase", ""):
        ct_hex = deco.rsa_encrypt_pkcs1v15_hex(sample, n_hex, e_hex)
        assert len(ct_hex) == 256 and ct_hex == ct_hex.lower()
        assert _decrypt_hex_blocks(priv, ct_hex, 128).decode("utf-8") == sample


def test_rsa_512_chunked_signatures_under_exact_and_over_53_bytes() -> None:
    priv = _make_512bit_rsa_key()
    nums = priv.public_key().public_numbers()
    n_hex, e_hex = format(nums.n, "x"), format(nums.e, "x")
    digest = deco.compute_auth_hash("example-passphrase")
    key_str = deco.format_aes_key_string(*deco.generate_aes_key_iv())
    for payload, expected_len in [
        (deco.build_signature(digest, 100, 32), 128),
        ("a" * deco.RSA_512_CHUNK_SIZE, 128),
        ("b" * (deco.RSA_512_CHUNK_SIZE + 1), 256),
        (deco.build_signature(digest, 100, 64, key_str), 256),
    ]:
        ct_hex = deco.rsa_encrypt_pkcs1v15_hex(payload, n_hex, e_hex, deco.RSA_512_CHUNK_SIZE)
        assert len(ct_hex) == expected_len and ct_hex == ct_hex.lower()
        assert _decrypt_hex_blocks(priv, ct_hex, 64).decode("utf-8") == payload


def test_rsa_invalid_inputs_raise_value_error() -> None:
    nums = _make_512bit_rsa_key().public_key().public_numbers()
    n_hex, e_hex = format(nums.n, "x"), format(nums.e, "x")
    bad = [("zz", e_hex, None), ("", e_hex, None), (n_hex, e_hex, 0), (n_hex, e_hex, True)]
    bad += [(n_hex, e_hex, deco.RSA_512_CHUNK_SIZE + 1), ("ff", e_hex, None), (n_hex, "4", None)]
    for bad_n, bad_e, bad_chunk in bad:
        with pytest.raises(ValueError):
            deco.rsa_encrypt_pkcs1v15_hex("hi", bad_n, bad_e, bad_chunk)


def test_aes_cbc_roundtrip_and_block_boundaries() -> None:
    key, iv = deco.generate_aes_key_iv()
    for sample in ("", "hi", "a" * 16, "b" * 32, '{"name":"Café-Router","ok":true}'):
        ct_b64 = deco.aes_cbc_encrypt_b64(sample, key, iv)
        raw_ct = base64.b64decode(ct_b64, validate=True)
        assert raw_ct and len(raw_ct) % deco.AES_KEY_LEN == 0
        assert deco.aes_cbc_decrypt_b64(ct_b64, key, iv) == sample


def test_aes_cbc_rejects_invalid_inputs() -> None:
    key, iv = deco.generate_aes_key_iv()
    other_key, _ = deco.generate_aes_key_iv()
    ct = deco.aes_cbc_encrypt_b64("hello", key, iv)
    raw = base64.b64decode(ct)
    bad = [(ct, "short", iv), (ct, key, "short"), (ct, "é" * 16, iv), ("not-b64!!", key, iv)]
    bad += [("", key, iv), (base64.b64encode(b"x" * 15).decode(), key, iv), (ct, other_key, iv)]
    bad.append((base64.b64encode(bytes([*raw[:-1], raw[-1] ^ 0xFF])).decode(), key, iv))
    for ct_b64, bad_k, bad_i in bad:
        with pytest.raises(ValueError):
            deco.aes_cbc_decrypt_b64(ct_b64, bad_k, bad_i)


def test_compute_auth_hash_and_build_signature() -> None:
    digest = deco.compute_auth_hash("example-passphrase")
    assert digest == hashlib.md5(b"adminexample-passphrase", usedforsecurity=False).hexdigest()
    custom = hashlib.md5(b"opsexample-passphrase", usedforsecurity=False).hexdigest()
    assert deco.compute_auth_hash("example-passphrase", "ops") == custom
    key, iv = deco.generate_aes_key_iv()
    ks = deco.format_aes_key_string(key, iv)
    data = deco.aes_cbc_encrypt_b64('{"operation":"login"}', key, iv)
    assert deco.build_signature(digest, 42, len(data), ks) == f"{ks}&h={digest}&s={42 + len(data)}"
    assert deco.build_signature(digest, 42, len(data)) == f"h={digest}&s={42 + len(data)}"
    bad = [("", 1, 1, None), ("bad hash", 1, 1, None), (digest, True, 1, None)]
    bad += [(digest, 1, False, None), (digest, 1, -1, None), (digest, 1, 1, "")]
    bad += [(digest, 1, 1, f"x={key}&i={iv}"), (digest, 1, 1, f"k={key}")]
    for args in bad:
        with pytest.raises(ValueError):
            deco.build_signature(*args)
