option_spec = {
    "OIDCClient": {
        "PROVIDER_URL": {
            "type": "string",
            "default": "http://127.0.0.1:5002/oauth",
            "envvars": ("KOLIBRI_OIDC_PROVIDER_URL",),
        },
        "CLIENT_URL": {
            "type": "string",
            "default": "http://localhost:8000",
            "envvars": ("KOLIBRI_OIDC_CLIENT_URL",),
        },
        "AUTHORIZATION_ENDPOINT": {
            "type": "string",
            "default": "",
            "envvars": ("KOLIBRI_OIDC_AUTHORIZATION_ENDPOINT",),
        },
        "TOKEN_ENDPOINT": {
            "type": "string",
            "default": "",
            "envvars": ("KOLIBRI_OIDC_TOKEN_ENDPOINT",),
        },
        "USERINFO_ENDPOINT": {
            "type": "string",
            "default": "",
            "envvars": ("KOLIBRI_OIDC_USERINFO_ENDPOINT",),
        },
        "ENDSESSION_ENDPOINT": {
            "type": "string",
            "default": "",
            "envvars": ("KOLIBRI_OIDC_ENDSESSION_ENDPOINT",),
        },
        "JWKS_URI": {
            "type": "string",
            "default": "",
            "envvars": ("KOLIBRI_OIDC_JWKS_URI",),
        },
        "VERIFY_SSL": {
            "type": "boolean",
            "default": False,
            "envvars": ("KOLIBRI_OIDC_VERIFY_SSL",),
        },
        "SCOPES": {
            "type": "string",
            "default": "openid profile email",
            "envvars": ("KOLIBRI_OIDC_SCOPES",),
        },
        "USERNAME_CLAIM": {
            "type": "string",
            "default": "",
            "envvars": ("KOLIBRI_OIDC_USERNAME_CLAIM",),
        },
        "ALLOWED_DOMAINS": {
            "type": "string",
            "default": "",
            "envvars": ("KOLIBRI_OIDC_ALLOWED_DOMAINS",),
        },
    }
}
