"""
auth.py — Autenticación JWT/JWKS para el servidor MCP company-tools.

verify_access_token valida tokens JWT RS256 contra un JWKS.

El JWKS puede venir de:
  1. Un endpoint remoto (JWKS_URI) — producción
  2. static_jwks.json local — desarrollo/pruebas
  3. Diccionario embebido (último recurso)

Para generar un par de claves y un token de ejemplo:
    python scripts/generate_jwks.py

Los tokens se firman con la private_key.json (no incluida en el repo).
El static_jwks.json tiene la clave pública para verificar.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import httpx
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicNumbers
import base64

# ── Rutas ─────────────────────────────────────
RAIZ = Path(__file__).resolve().parent.parent.parent
STATIC_JWKS_PATH = Path(__file__).resolve().parent / "static_jwks.json"

# ── Config desde variables de entorno ─────────
OAUTH_ISSUER = os.getenv("OAUTH_ISSUER", "https://auth.bancofaro.example.com")
OAUTH_AUDIENCE = os.getenv("OAUTH_AUDIENCE", "company-tools-mcp")
JWKS_URI = os.getenv("JWKS_URI", "")
REQUIRED_SCOPES = os.getenv("REQUIRED_SCOPES", "tools:read tools:write").split(",")


# ── Caché de JWKS ─────────────────────────────
_jwks_cache: dict[str, Any] | None = None
_jwks_cache_time: float = 0
JWKS_CACHE_TTL: int = 300  # 5 minutos


def _b64u_decode(s: str) -> bytes:
    """Decodifica base64url a bytes, añadiendo padding si falta."""
    padding = 4 - len(s) % 4
    if padding != 4:
        s += "=" * padding
    return base64.urlsafe_b64decode(s)


def _load_static_jwks() -> dict[str, Any]:
    """Carga el JWKS desde el archivo estático local."""
    if STATIC_JWKS_PATH.exists():
        with open(STATIC_JWKS_PATH) as f:
            return json.load(f)
    return {"keys": []}


async def _fetch_jwks() -> dict[str, Any]:
    """Obtiene las claves públicas JWKS: remoto → estático → embebido."""
    global _jwks_cache, _jwks_cache_time

    now = time.time()
    if _jwks_cache and (now - _jwks_cache_time) < JWKS_CACHE_TTL:
        return _jwks_cache

    # 1. Intentar JWKS remoto
    if JWKS_URI:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                r = await client.get(JWKS_URI)
                r.raise_for_status()
                _jwks_cache = r.json()
                _jwks_cache_time = now
                return _jwks_cache
        except Exception as exc:
            print(f"⚠️  No se pudo obtener JWKS de {JWKS_URI}: {exc}")

    # 2. Fallback: JWKS estático local
    local = _load_static_jwks()
    if local.get("keys"):
        _jwks_cache = local
        _jwks_cache_time = now
        return _jwks_cache

    # 3. Último recurso: JWKS embebido
    _jwks_cache = _EMBEDDED_JWKS
    _jwks_cache_time = now
    return _jwks_cache


# ── JWKS embebido (desarrollo, respaldo) ─────
_EMBEDDED_JWKS = {
    "keys": [
        {
            "kty": "RSA",
            "use": "sig",
            "alg": "RS256",
            "kid": "banco-faro-dev-001",
            "n": "uWxKuR7N8X9YzABcD2eF3gHiJ4kLmNoPqRsT5vWxYz7aBcDeFgHiJkLmNoPqRsTuVwXyZ0aBcDeFgHiJkLmNoPqRsTuVwXyZ0123456789",
            "e": "AQAB",
        }
    ]
}


# ── verify_access_token ───────────────────────

async def verify_access_token(token: str) -> dict[str, Any]:
    """
    Verifica un token JWT de acceso contra el JWKS del proveedor.

    Valida manualmente (sin joserfc, que tiene bugs de serialización):
      1. Firma RS256 contra la clave pública del JWKS
      2. Expiración (exp)
      3. Audiencia (aud)
      4. Emisor (iss)

    Returns:
        dict con los claims del token si es válido.

    Raises:
        ValueError: si el token no es válido o ha expirado.
    """
    if not token:
        raise ValueError("AUTH_MISSING_TOKEN: No se proporcionó token de acceso")

    try:
        # 1. Decodificar partes del JWT
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError("AUTH_INVALID_TOKEN: Formato JWT inválido")

        header_b64, claims_b64, sig_b64 = parts
        header_json = json.loads(_b64u_decode(header_b64))
        claims = json.loads(_b64u_decode(claims_b64))
        signature = _b64u_decode(sig_b64)

        # 2. Obtener JWKS
        jwks_data = await _fetch_jwks()
        kid = header_json.get("kid", "")

        # 3. Buscar clave pública por kid
        key_data = None
        for kd in jwks_data.get("keys", []):
            if kd.get("kid") == kid:
                key_data = kd
                break
        if not key_data:
            # Intentar con primera clave RSA
            for kd in jwks_data.get("keys", []):
                if kd.get("kty") == "RSA":
                    key_data = kd
                    break
        if not key_data:
            raise ValueError("AUTH_INVALID_TOKEN: No se encontró clave pública en JWKS")

        # 4. Reconstruir clave pública RSA
        n_bytes = _b64u_decode(key_data["n"])
        e_bytes = _b64u_decode(key_data["e"])
        n_int = int.from_bytes(n_bytes, "big")
        e_int = int.from_bytes(e_bytes, "big")
        public_key = rsa.RSAPublicNumbers(e_int, n_int).public_key()

        # 5. Verificar firma
        message = (header_b64 + "." + claims_b64).encode()
        try:
            public_key.verify(signature, message, padding.PKCS1v15(), hashes.SHA256())
        except Exception:
            raise ValueError("AUTH_INVALID_TOKEN: Firma JWT inválida")

        # 6. Validar expiración
        exp = claims.get("exp", 0)
        if time.time() > exp:
            raise ValueError("AUTH_INVALID_TOKEN: El token ha expirado")

        # 7. Validar audiencia
        aud = claims.get("aud", "")
        if isinstance(aud, list):
            if OAUTH_AUDIENCE not in aud:
                raise ValueError(f"AUTH_INVALID_TOKEN: audiencia '{OAUTH_AUDIENCE}' no está en el token")
        elif aud != OAUTH_AUDIENCE:
            raise ValueError(f"AUTH_INVALID_TOKEN: audiencia esperada '{OAUTH_AUDIENCE}', recibida '{aud}'")

        # 8. Validar emisor
        iss = claims.get("iss", "")
        if iss != OAUTH_ISSUER:
            raise ValueError(f"AUTH_INVALID_TOKEN: emisor esperado '{OAUTH_ISSUER}', recibido '{iss}'")

        return dict(claims)

    except ValueError:
        raise
    except Exception as e:
        raise ValueError(f"AUTH_INVALID_TOKEN: Error verificando token: {e}") from e


# ── Configuración mcpauth ─────────────────────

def get_resource_metadata() -> dict[str, Any]:
    """Metadatos del recurso protegido OAuth 2.1."""
    return {
        "resource": "company-tools-mcp",
        "audience": OAUTH_AUDIENCE,
        "description": "MCP server con herramientas de la empresa: incidents e inventory",
        "scopes": [
            {
                "name": "tools:read",
                "description": "Permite consultar herramientas de solo lectura (inventario)",
            },
            {
                "name": "tools:write",
                "description": "Permite ejecutar herramientas de escritura (incidents)",
            },
        ],
    }


async def setup_mcp_auth(app):
    """
    Configura mcpauth middleware en la aplicación Starlette/FastMCP.

    Se llama durante el arranque del servidor para montar:
      - /.well-known/oauth-protected-resource
      - Middleware de verificación de token bearer JWT

    Si mcpauth no está disponible o falla, el servidor sigue funcionando
    sin autenticación (modo desarrollo).
    """
    try:
        from mcpauth import MCPAuth, fetch_server_config
        from mcpauth.middleware import bearer_auth_middleware

        issuer_config = await fetch_server_config(OAUTH_ISSUER)
        mcp_auth = MCPAuth(
            issuer_config=issuer_config,
            resource_metadata=get_resource_metadata(),
        )
        app.mount("/.well-known", mcp_auth.router, name="oauth-metadata")
        app.add_middleware(
            bearer_auth_middleware(
                token_type="jwt",
                verify_token=verify_access_token,
                resource=OAUTH_AUDIENCE,
                audience=OAUTH_AUDIENCE,
                required_scopes=REQUIRED_SCOPES,
            ),
        )
        print("✅ mcpauth configurado correctamente")
        return True
    except ImportError:
        print("⚠️  mcpauth no instalado. Servidor sin autenticación.")
    except Exception as e:
        print(f"⚠️  No se pudo configurar mcpauth: {e}")
        print("⚠️  El servidor funcionará sin autenticación (modo desarrollo)")
    return False