# -*- coding: utf-8 -*-

from urllib.parse import urlencode

import requests

from odoo.exceptions import UserError


MICROSOFT_AUTHORIZATION_URL = (
    'https://login.microsoftonline.com/'
    'common/oauth2/v2.0/authorize'
)

MICROSOFT_TOKEN_URL = (
    'https://login.microsoftonline.com/'
    'common/oauth2/v2.0/token'
)

MICROSOFT_SCOPES = [
    'openid',
    'profile',
    'offline_access',
    'User.Read',
    'Files.ReadWrite.All',
]


def _validate_oauth_config(config, require_secret=False):
    """Validate the required OAuth configuration."""

    config = config.sudo()

    required_fields = {
        'client_id': "Please configure the Microsoft Client ID.",
        'tenant_id': "Please configure the Microsoft Tenant ID.",
        'redirect_uri': "The OAuth Redirect URI is not configured.",
    }

    if require_secret:
        required_fields['client_secret'] = (
            "Please configure the Microsoft Client Secret."
        )

    for field, message in required_fields.items():
        if not getattr(config, field):
            raise UserError(message)

def generate_authorization_url(config, state):
    """Generate the Microsoft OAuth authorization URL."""

    _validate_oauth_config(config)

    if not state:
        raise UserError("OAuth state is required.")

    config = config.sudo()

    authorization_endpoint = MICROSOFT_AUTHORIZATION_URL

    params = {
        'client_id': config.client_id,
        'response_type': 'code',
        'redirect_uri': config.redirect_uri,
        'response_mode': 'query',
        'scope': ' '.join(MICROSOFT_SCOPES),
        'state': state,
    }

    return f"{authorization_endpoint}?{urlencode(params)}"

def _request_token(config, grant_type, **extra_data):
    """Send a token request to Microsoft."""

    _validate_oauth_config(config, require_secret=True)

    config = config.sudo()

    token_endpoint = MICROSOFT_TOKEN_URL

    data = {
        'client_id': config.client_id,
        'client_secret': config.client_secret,
        'grant_type': grant_type,
        'scope': ' '.join(MICROSOFT_SCOPES),
        **extra_data,
    }

    try:
        response = requests.post(
            token_endpoint,
            data=data,
            timeout=15,
        )
    except requests.RequestException as error:
        raise UserError(
            "Unable to connect to Microsoft OAuth service."
        ) from error

    if not response.ok:
        raise UserError(
            "Microsoft OAuth token request failed. "
            "Please check the Entra application configuration."
        )

    token_data = response.json()

    if not token_data.get('access_token'):
        raise UserError(
            "Microsoft OAuth response did not contain an access token."
        )

    return token_data


def exchange_code_for_token(config, authorization_code):
    """Exchange the Microsoft authorization code for OAuth tokens."""

    if not authorization_code:
        raise UserError(
            "Microsoft authorization code is required."
        )

    config = config.sudo()

    return _request_token(
        config,
        'authorization_code',
        code=authorization_code,
        redirect_uri=config.redirect_uri,
    )


def refresh_access_token(config):
    """Refresh the Microsoft access token."""

    config_sudo = config.sudo()

    if not config_sudo.refresh_token:
        raise UserError(
            "No Microsoft refresh token is available."
        )

    return _request_token(
        config_sudo,
        'refresh_token',
        refresh_token=config_sudo.refresh_token,
    )