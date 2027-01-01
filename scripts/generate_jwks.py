#!/usr/bin/env python3
"""
generate_jwks.py — Genera par RSA-256 y token JWT de prueba.

Uso:
    python scripts/generate_jwks.py

Salida:
    - private_key.json  → clave privada (para firmar tokens)
    - jwks.json         → JWKS público (para verificar tokens)
    - token.txt         → Token JWT de ejemplo (válido 1 hora)

Luego:
    Copia jwks.json a mcps/company_tools/static_jwks.json
    o configuralo como JWKS_URI para que lo sirva un endpoint HTTP.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
import base64

RAIZ = Path(__file__).resolve().parent.parent
OUT_DIR = RAIZ / "mcps" / "company_tools"


def _b64u_encode(data: bytes) -> str:
    """Codifica bytes a base64url sin padding."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64u_decode(s: str) -> bytes:
    """Decodifica base64url a bytes, añadiendo padding si falta."""
    pad = 4 - len(s) % 4
    if pad != 4:
        s += "=" * pad
    return base64.urlsafe_b64decode(s)


def _rsa_pub_to_jwk(pub_key, kid: str) -> dict:
    """Convierte una clave pública RSA a formato JWK."""
    pub_nums = pub_key.public_numbers()
    n_b64 = _b64u_encode(pub_nums.n.to_bytes((pub_nums.n.bit_length() + 7) // 8, "big"))
    e_b64 = _b64u_encode(pub_nums.e.to_bytes((pub_nums.e.bit_length() + 7) // 8, "big"))
    return {
        "kty": "RSA",
        "use": "sig",
        "alg": "RS256",
        "kid": kid,
        "n": n_b64,
        "e": e_b64,
    }


def _rsa_priv_to_jwk(priv_key, kid: str) -> dict:
    """Convierte una clave privada RSA a formato JWK (incluye d, p, q, dp, dq, qi)."""
    priv_nums = priv_key.private_numbers()
    pub_nums = priv_nums.public_numbers

    n_b64 = _b64u_encode(pub_nums.n.to_bytes((pub_nums.n.bit_length() + 7) // 8, "big"))
    e_b64 = _b64u_encode(pub_nums.e.to_bytes((pub_nums.e.bit_length() + 7) // 8, "big"))
    d_b64 = _b64u_encode(priv_nums.d.to_bytes((priv_nums.d.bit_length() + 7) // 8, "big"))
    p_b64 = _b64u_encode(priv_nums.p.to_bytes((priv_nums.p.bit_length() + 7) // 8, "big"))
    q_b64 = _b64u_encode(priv_nums.q.to_bytes((priv_nums.q.bit_length() + 7) // 8, "big"))
    dp_b64 = _b64u_encode(priv_nums.dmp1.to_bytes((priv_nums.dmp1.bit_length() + 7) // 8, "big"))
    dq_b64 = _b64u_encode(priv_nums.dmq1.to_bytes((priv_nums.dmq1.bit_length() + 7) // 8, "big"))
    qi_b64 = _b64u_encode(priv_nums.iqmp.to_bytes((priv_nums.iqmp.bit_length() + 7) // 8, "big"))

    return {
        "kty": "RSA",
        "use": "sig",
        "alg": "RS256",
        "kid": kid,
        "n": n_b64,
        "e": e_b64,
        "d": d_b64,
        "p": p_b64,
        "q": q_b64,
        "dp": dp_b64,
        "dq": dq_b64,
        "qi": qi_b64,
    }


def sign_jwt_rs256(claims: dict, priv_key, kid: str) -> str:
    """Firma manualmente un JWT RS256 usando cryptography."""
    # Header
    header = {"alg": "RS256", "kid": kid, "typ": "JWT"}
    header_b64 = _b64u_encode(json.dumps(header, separators=(",", ":")).encode())

    # Claims
    claims_b64 = _b64u_encode(json.dumps(claims, separators=(",", ":")).encode())

    # Firmar
    message = (header_b64 + "." + claims_b64).encode()
    signature = priv_key.sign(message, padding.PKCS1v15(), hashes.SHA256())
    sig_b64 = _b64u_encode(signature)

    return header_b64 + "." + claims_b64 + "." + sig_b64


def main():
    # 1. Generar par RSA-2048
    priv_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_key = priv_key.public_key()

    kid = "banco-faro-dev-001"

    # 2. Convertir a JWK
    pub_jwk = _rsa_pub_to_jwk(pub_key, kid)
    priv_jwk = _rsa_priv_to_jwk(priv_key, kid)
    jwks = {"keys": [pub_jwk]}

    # 3. Guardar archivos
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    with open(OUT_DIR / "private_key.json", "w") as f:
        json.dump(priv_jwk, f, indent=2)
    print(f"✅ private_key.json guardado en {OUT_DIR}")

    with open(OUT_DIR / "static_jwks.json", "w") as f:
        json.dump(jwks, f, indent=2)
    print(f"✅ static_jwks.json guardado en {OUT_DIR}")

    # 4. Generar token de ejemplo
    now = int(time.time())
    claims = {
        "sub": "agent-001",
        "iss": "https://auth.bancofaro.example.com",
        "aud": "company-tools-mcp",
        "exp": now + 3600,
        "iat": now,
        "scope": "tools:read tools:write",
    }

    token = sign_jwt_rs256(claims, priv_key, kid)

    with open(OUT_DIR / "token_ejemplo.txt", "w") as f:
        f.write(token)
    print(f"✅ token_ejemplo.txt guardado en {OUT_DIR}")

    # 5. Auto-verificar
    print(f"\n🔐 Verificando token...")

    # Decodificar partes
    parts = token.split(".")
    claims_decoded = json.loads(_b64u_decode(parts[1]))
    print(f"   sub: {claims_decoded['sub']}")
    print(f"   iss: {claims_decoded['iss']}")
    print(f"   aud: {claims_decoded['aud']}")
    print(f"   exp: {claims_decoded['exp'] - now}s desde ahora")

    # Verificar firma
    message = (parts[0] + "." + parts[1]).encode()
    signature = _b64u_decode(parts[2])
    try:
        pub_key.verify(signature, message, padding.PKCS1v15(), hashes.SHA256())
        print(f"✅ Firma verificada correctamente")
    except Exception as e:
        print(f"❌ Error de verificación: {e}")

    print(f"\n🔑 Token de ejemplo (válido 1 hora):")
    print(token[:80] + "...")


if __name__ == "__main__":
    main()