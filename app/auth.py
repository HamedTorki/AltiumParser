from dataclasses import dataclass

import requests
from flask import jsonify, g, request


class AuthConfigurationError(RuntimeError):
    pass


class AuthValidationError(RuntimeError):
    pass


@dataclass
class OIDCSettings:
    issuer_url: str
    jwks_url: str
    audience: str
    algorithms: list[str]
    exempt_paths: set[str]
    verify_tls: bool
    request_timeout: int


class OIDCValidator:
    def __init__(self, settings: OIDCSettings):
        jwt = _require_jwt_module()
        self.settings = settings
        self._jwks_client = jwt.PyJWKClient(
            settings.jwks_url,
            cache_keys=True,
            timeout=settings.request_timeout,
        )

    def validate_token(self, token: str):
        jwt = _require_jwt_module()
        try:
            signing_key = self._jwks_client.get_signing_key_from_jwt(token)
            return jwt.decode(
                token,
                signing_key.key,
                algorithms=self.settings.algorithms,
                audience=self.settings.audience or None,
                issuer=self.settings.issuer_url or None,
                options={
                    "require": ["exp", "iat"],
                    "verify_aud": bool(self.settings.audience),
                    "verify_iss": bool(self.settings.issuer_url),
                },
            )
        except jwt.PyJWTError as exc:
            raise AuthValidationError(str(exc)) from exc


def _require_jwt_module():
    try:
        import jwt
    except ImportError as exc:
        raise AuthConfigurationError(
            "PyJWT is not installed. Run 'pip install -r requirements.txt' or rebuild the Docker image."
        ) from exc
    return jwt


def _discover_jwks_url(issuer_url: str, verify_tls: bool, request_timeout: int) -> str:
    if not issuer_url:
        raise AuthConfigurationError("Set OIDC_ISSUER_URL or OIDC_JWKS_URL when AUTH_REQUIRED=true.")

    discovery_url = f"{issuer_url.rstrip('/')}/.well-known/openid-configuration"
    try:
        response = requests.get(
            discovery_url,
            timeout=request_timeout,
            verify=verify_tls,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise AuthConfigurationError(
            f"Failed to fetch OIDC discovery document from {discovery_url}: {exc}"
        ) from exc

    payload = response.json()
    jwks_url = payload.get("jwks_uri", "")
    if not jwks_url:
        raise AuthConfigurationError("OIDC discovery document did not contain 'jwks_uri'.")
    return jwks_url


def init_auth(app):
    if not app.config.get("AUTH_REQUIRED"):
        return

    jwks_url = app.config.get("OIDC_JWKS_URL", "")
    if not jwks_url:
        jwks_url = _discover_jwks_url(
            issuer_url=app.config.get("OIDC_ISSUER_URL", ""),
            verify_tls=app.config["VERIFY_TLS"],
            request_timeout=app.config["REQUEST_TIMEOUT"],
        )

    settings = OIDCSettings(
        issuer_url=app.config.get("OIDC_ISSUER_URL", ""),
        jwks_url=jwks_url,
        audience=app.config.get("OIDC_AUDIENCE", ""),
        algorithms=app.config.get("OIDC_ALGORITHMS", ["RS256"]),
        exempt_paths=set(app.config.get("AUTH_EXEMPT_PATHS", ["/health"])),
        verify_tls=app.config["VERIFY_TLS"],
        request_timeout=app.config["REQUEST_TIMEOUT"],
    )
    app.extensions["oidc_settings"] = settings

    @app.before_request
    def require_bearer_token():
        if any(
            request.path == exempt_path
            or (exempt_path.endswith("/") and request.path.startswith(exempt_path))
            for exempt_path in settings.exempt_paths
        ):
            return None

        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return (
                jsonify({"error": "Missing or invalid Authorization header. Expected 'Bearer <token>'."}),
                401,
            )

        token = auth_header.split(" ", 1)[1].strip()
        if not token:
            return jsonify({"error": "Missing bearer token."}), 401

        validator = app.extensions.get("oidc_validator")
        if validator is None:
            validator = OIDCValidator(settings)
            app.extensions["oidc_validator"] = validator

        try:
            claims = validator.validate_token(token)
        except AuthValidationError as exc:
            return jsonify({"error": f"Invalid access token: {exc}"}), 401

        g.auth_claims = claims
        return None
