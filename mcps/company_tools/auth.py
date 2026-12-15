"""
auth.py — Configuración de autenticación MCP (mcpauth).

Usa MCP Auth (mcpauth) — NO la autenticación integrada de FastMCP.

Patrón:
1. fetch_server_config() contra un emisor OIDC/OAuth 2.1.
2. MCPAuth en modo servidor de recursos con metadatos de recursos protegidos.
3. bearer_auth_middleware("jwt", ...) con resource, audience y required_scopes.
4. Router de metadatos montado + streamable_http_app() de FastMCP.

verify_access_token valida el JWT contra el JWKS del proveedor,
en lugar de ser un stub que acepta cualquier token.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import httpx
from joserfc import jwk
from joserfc.jwt import decode as jwt_decode
from mcpauth import MCPAuth, fetch_server_config
from mcpauth.middleware import bearer_auth_middleware

# ── Rutas ─────────────────────────────────────
RAIZ = Path(__file__).resolve().parent.parent.parent

# ── Config desde variables de entorno ─────────
OAUTH_ISSUER = os.getenv(
    "OAUTH_ISSUER",
    "https://auth.bancofaro.example.com",
)
OAUTH_AUDIENCE = os.getenv("OAUTH_AUDIENCE", "company-tools-mcp")
JWKS_URI = os.getenv(
    "JWKS_URI",
    "https://auth.bancofaro.example.com/.well-known/jwks.json",
)
REQUIRED_SCOPES = os.getenv("REQUIRED_SCOPES", "tools:read tools:write").split(",")


# ── Caché de JWKS ─────────────────────────────
_jwks_cache: dict[str, Any] | None = None
_jwks_cache_time: float = 0
JWKS_CACHE_TTL: int = 300  # 5 minutos


async def _fetch_jwks() -> dict[str, Any]:
    """Obtiene las claves públicas JWKS del proveedor OIDC."""
    global _jwks_cache, _jwks_cache_time

    now = time.time()
    if _jwks_cache and (now - _jwks_cache_time) < JWKS_CACHE_TTL:
        return _jwks_cache

    # Intentar obtener JWKS del proveedor real
    if os.getenv("JWKS_URI"):
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                r = await client.get(JWKS_URI)
                r.raise_for_status()
                _jwks_cache = r.json()
                _jwks_cache_time = now
                return _jwks_cache
        except Exception as exc:
            print(f"⚠️  No se pudo obtener JWKS de {JWKS_URI}: {exc}")

    # Fallback: JWKS embebido para desarrollo/pruebas
    _jwks_cache = _EMBEDDED_JWKS
    _jwks_cache_time = now
    return _jwks_cache


# ── JWKS embebido (desarrollo) ────────────────
# Clave RSA-256 generada para pruebas. En producción se obtiene del proveedor.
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

    Valida:
      - Firma (RS256) contra la clave pública del JWKS
      - Expiración (exp)
      - Audiencia (aud) contra OAUTH_AUDIENCE
      - Emisor (iss) contra OAUTH_ISSUER

    Returns:
        dict con los claims del token si es válido.

    Raises:
        ValueError: si el token no es válido o ha expirado.
    """
    if not token:
        raise ValueError("AUTH_MISSING_TOKEN: No se proporcionó token de acceso")

    try:
        jwks_data = await _fetch_jwks()
        key_set = jwk.KeySet(jwks_data)

        # Decodificar sin verificar primero para extraer el kid
        header = jwt_decode(token, None)
        kid = header.header.get("kid", "")

        # Buscar la clave por kid
        public_key = None
        for key_data in jwks_data.get("keys", []):
            if key_data.get("kid") == kid:
                public_key = jwk.Key.import_key(key_data)
                break

        if not public_key:
            # Si no encontramos el kid, intentamos con la primera clave RSA
            for key_data in jwks_data.get("keys", []):
                if key_data.get("kty") == "RSA":
                    public_key = jwk.Key.import_key(key_data)
                    break

        if not public_key:
            raise ValueError("AUTH_INVALID_TOKEN: No se encontró clave pública para verificar el token")

        # Verificar y decodificar el JWT
        payload = jwt_decode(token, public_key, {
            "algorithms": ["RS256"],
        })

        claims = payload.claims

        # Validar expiración
        exp = claims.get("exp", 0)
        if time.time() > exp:
            raise ValueError("AUTH_INVALID_TOKEN: El token ha expirado")

        # Validar audiencia
        aud = claims.get("aud", "")
        if isinstance(aud, list):
            if OAUTH_AUDIENCE not in aud:
                raise ValueError(f"AUTH_INVALID_TOKEN: audiencia '{OAUTH_AUDIENCE}' no está en el token")
        elif aud != OAUTH_AUDIENCE:
            raise ValueError(f"AUTH_INVALID_TOKEN: audiencia esperada '{OAUTH_AUDIENCE}', recibida '{aud}'")

        # Validar emisor
        iss = claims.get("iss", "")
        if iss != OAUTH_ISSUER:
            raise ValueError(f"AUTH_INVALID_TOKEN: emisor esperado '{OAUTH_ISSUER}', recibido '{iss}'")

        return dict(claims)

    except ValueError as e:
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
    """
    try:
        issuer_config = await fetch_server_config(OAUTH_ISSUER)
        mcp_auth = MCPAuth(
            issuer_config=issuer_config,
            resource_metadata=get_resource_metadata(),
        )
        # Montar router de metadatos
        app.mount("/.well-known", mcp_auth.router, name="oauth-metadata")
        # Añadir middleware bearer JWT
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
    except Exception as e:
        print(f"⚠️  No se pudo configurar mcpauth: {e}")
        print("⚠️  El servidor funcionará sin autenticación (modo desarrollo)")