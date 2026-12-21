# -*- coding: utf-8 -*-

import secrets

from markupsafe import escape

from odoo import http
from odoo.exceptions import AccessError, UserError
from odoo.http import request

from ..services.oauth_service import (
    exchange_code_for_token,
    generate_authorization_url,
)


class OneDriveOAuthController(http.Controller):

    def _get_config(self, config_id):
        """Retrieve and validate the OneDrive configuration."""

        config = request.env['kz.onedrive.config'].browse(
            config_id
        ).exists()

        if not config:
            raise AccessError("OneDrive configuration not found.")

        config.check_access_rights('read')
        config.check_access_rule('read')

        if config.company_id not in request.env.companies:
            raise AccessError(
                "You cannot access this company's OneDrive configuration."
            )

        return config

    def _store_oauth_state(self, state, config_id):
        """Store an OAuth state and its configuration ID in the session."""

        stored_states = dict(
            request.session.get('onedrive_oauth_states', {})
        )

        stored_states[state] = config_id
        request.session['onedrive_oauth_states'] = stored_states

    def _get_oauth_config_id(self, state):
        """Retrieve and consume the configuration ID for an OAuth state."""

        stored_states = dict(
            request.session.get('onedrive_oauth_states', {})
        )

        config_id = stored_states.get(state)

        if not config_id:
            raise AccessError(
                "Invalid or expired OAuth state."
            )

        # OAuth state is single-use.
        stored_states.pop(state, None)
        request.session['onedrive_oauth_states'] = stored_states

        return config_id

    def _oauth_error_response(self, message, config_id=None):
        """Show a readable OAuth error and a link back to the configuration."""

        back_url = '/web'
        if config_id:
            back_url = (
                '/web#id=%s&model=kz.onedrive.config&view_type=form'
                % int(config_id)
            )

        body = (
            "<!DOCTYPE html><html><head><meta charset='utf-8'>"
            "<title>OneDrive</title></head>"
            "<body style='font-family:sans-serif;padding:40px;'>"
            "<h2>OneDrive connection failed</h2>"
            "<p>%s</p>"
            "<p><a href='%s'>Back to OneDrive Configuration</a></p>"
            "</body></html>"
        ) % (escape(message), escape(back_url))

        return request.make_response(
            body,
            headers=[('Content-Type', 'text/html; charset=utf-8')],
        )

    @http.route(
        '/onedrive/oauth/authorize/<int:config_id>',
        type='http',
        auth='user',
        methods=['GET'],
    )
    def authorize_onedrive(self, config_id, **kwargs):
        """Start the Microsoft OAuth authorization flow."""

        try:
            if not request.env.user.has_group('base.group_system'):
                raise AccessError(
                    "You are not allowed to connect OneDrive."
                )

            config = self._get_config(config_id)

            state = secrets.token_urlsafe(32)
            self._store_oauth_state(state, config.id)

            authorization_url = generate_authorization_url(
                config,
                state
            )
            return request.redirect(
                authorization_url,
                local=False,
            )
        except (AccessError, UserError) as error:
            return self._oauth_error_response(str(error), config_id)

    @http.route(
        '/onedrive/oauth/callback',
        type='http',
        auth='user',
        methods=['GET'],
    )
    def oauth_callback(self, **kwargs):
        """Handle the Microsoft OAuth callback."""

        config_id = None
        try:
            code = kwargs.get('code')
            state = kwargs.get('state')

            error = kwargs.get('error')
            error_description = kwargs.get('error_description')

            if error:
                message = f"Microsoft OAuth error: {error}"

                if error_description:
                    message += f" - {error_description}"

                raise UserError(message)

            if not code:
                raise UserError(
                    "Authorization code was not returned by Microsoft."
                )

            if not state:
                raise UserError(
                    "OAuth state was not returned by Microsoft."
                )

            config_id = self._get_oauth_config_id(state)
            config = self._get_config(config_id)

            token_data = exchange_code_for_token(
                config,
                code,
            )

            config._store_oauth_tokens(token_data)

            config.connection_status = 'connected'

            return request.redirect(
                '/web#id=%s&model=kz.onedrive.config&view_type=form'
                % config.id
            )
        except (AccessError, UserError) as error:
            return self._oauth_error_response(str(error), config_id)