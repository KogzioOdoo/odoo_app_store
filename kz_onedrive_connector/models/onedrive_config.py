# -*- coding: utf-8 -*-

import logging
from datetime import timedelta

from odoo import models, fields, api
from odoo.exceptions import UserError

from ..services.graph_service import (
    get_current_user,
    get_drive,
    list_root_items,
    list_item_children,
    get_item_details,
    list_all_root_items,
    list_all_item_children,
)
from ..services.oauth_service import _validate_oauth_config

_logger = logging.getLogger(__name__)


class OneDriveConfig(models.Model):
    _name = 'kz.onedrive.config'
    _description = 'OneDrive Configuration'

    name = fields.Char(
        string='Configuration Name',
        required=True,
        default='OneDrive Configuration'
    )

    active = fields.Boolean(
        string='Active',
        default=True
    )

    company_id = fields.Many2one(
        'res.company',
        string='Company',
        required=True,
        default=lambda self: self.env.company
    )

    client_id = fields.Char(
        string='Application (Client) ID',
        groups='base.group_system'
    )

    tenant_id = fields.Char(
        string='Directory (Tenant) ID',
        groups='base.group_system'
    )

    client_secret = fields.Char(
        string='Client Secret',
        copy=False,
        groups='base.group_system'
    )

    redirect_uri = fields.Char(
        string='Redirect URI',
        readonly=True,
        compute='_compute_redirect_uri',
        copy=False,
        groups='base.group_system'
    )
    access_token = fields.Char(
        string='Access Token',
        copy=False,
        groups='base.group_system',
    )

    refresh_token = fields.Char(
        string='Refresh Token',
        copy=False,
        groups='base.group_system',
    )

    token_expires_at = fields.Datetime(
        string='Token Expires At',
        copy=False,
        groups='base.group_system',
    )
    connection_status = fields.Selection(
        [
            ('not_connected', 'Not Connected'),
            ('connected', 'Connected'),
            ('error', 'Error'),
        ],
        string='Connection Status',
        default='not_connected',
        readonly=True,
    )
    responsible_user_id = fields.Many2one(
        'res.users',
        string='Responsible User',
        default=lambda self: self.env.user,
        domain=lambda self: [
            ('share', '=', False),
            '|',
            ('group_ids', 'in', [
                self.env.ref('base.group_system').id
            ]),
            ('group_ids', 'in', [
                self.env.ref(
                    'kz_onedrive_connector.group_onedrive_responsible'
                ).id
            ]),
        ],
        help=(
            'Only System Administrators and users belonging to '
            'the OneDrive Responsible group can be assigned.'
        ),
    )
    _unique_company = models.Constraint(
        "UNIQUE(company_id)",
        "Only one OneDrive configuration is allowed per company.",
    )

    def _compute_redirect_uri(self):
        """Generate the OneDrive OAuth callback URI."""
        base_url = self.env['ir.config_parameter'].sudo().get_param(
            'web.base.url'
        )

        callback_path = '/onedrive/oauth/callback'

        for record in self:
            record.redirect_uri = (
                f"{base_url.rstrip('/')}{callback_path}"
                if base_url
                else callback_path
            )

    def _store_oauth_tokens(self, token_data):
        """Store OAuth tokens and calculate their expiry time."""

        self.ensure_one()
        config_sudo = self.sudo()

        access_token = token_data.get('access_token')
        refresh_token = (
                token_data.get('refresh_token')
                or config_sudo.refresh_token
        )
        expires_in = token_data.get('expires_in')

        if not access_token:
            raise UserError(
                "Microsoft OAuth response did not contain an access token."
            )

        if not refresh_token:
            raise UserError(
                "Microsoft OAuth response did not contain a refresh token."
            )

        if expires_in is None:
            raise UserError(
                "Microsoft OAuth response did not contain token expiry information."
            )

        expires_at = fields.Datetime.now() + timedelta(
            seconds=int(expires_in)
        )

        config_sudo.write({
            'access_token': access_token,
            'refresh_token': refresh_token,
            'token_expires_at': expires_at,
        })

    def _format_onedrive_items(self, items):
        """Format OneDrive items for display."""
        lines = []

        for item in items:
            item_name = item.get('name', 'Unnamed')
            item_id = item.get('id', '')

            if item.get('folder'):
                item_type = 'Folder'
            elif item.get('file'):
                item_type = 'File'
            else:
                item_type = 'Unknown'

            lines.append(
                f"{item_type}: {item_name} (ID: {item_id})"
            )

        return lines

    def action_connect_onedrive(self):
        """Redirect the user to the Microsoft OAuth authorization route."""

        self.ensure_one()
        _validate_oauth_config(self)

        return {
            'type': 'ir.actions.act_url',
            'url': f'/onedrive/oauth/authorize/{self.id}',
            'target': 'self',
        }

    def action_test_graph_api(self):
        """Test Microsoft Graph API and OneDrive access."""

        self.ensure_one()

        user_data = get_current_user(self)
        drive_data = get_drive(self)
        root_items_data = list_root_items(self)

        display_name = user_data.get('displayName')
        user_principal_name = user_data.get('userPrincipalName')

        drive_name = drive_data.get('name')

        root_items = root_items_data.get('value', [])

        message = "Microsoft Graph API connection successful."

        if display_name:
            message += f"\nConnected account: {display_name}"

        if user_principal_name:
            message += f"\nUser: {user_principal_name}"

        if drive_name:
            message += f"\nOneDrive: {drive_name}"

        message += f"\nRoot items found: {len(root_items)}"

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'OneDrive Connection Successful',
                'message': message,
                'type': 'success',
                'sticky': True,
            },
        }

    # def action_test_onedrive_items(self):
    #     """Fetch and store OneDrive root files and folders."""
    #     self.ensure_one()
    #
    #     root_items = list_all_root_items(self)
    #
    #     item_model = self.env['kz.onedrive.item']
    #
    #     item_model._sync_graph_tree(
    #         self,
    #         root_items,
    #         sync_content=False,
    #     )
    #
    #     # Find items that were deleted from OneDrive
    #     # and are waiting for user confirmation.
    #     pending_item = item_model.search([
    #         ('config_id', '=', self.id),
    #         ('deletion_pending', '=', True),
    #     ], limit=1)
    #
    #     if pending_item:
    #         wizard = self.env['kz.onedrive.deletion.wizard'].create({
    #             'item_id': pending_item.id,
    #         })
    #
    #         return {
    #             'type': 'ir.actions.act_window',
    #             'name': 'OneDrive Item Deleted',
    #             'res_model': 'kz.onedrive.deletion.wizard',
    #             'res_id': wizard.id,
    #             'view_mode': 'form',
    #             'target': 'new',
    #         }
    #
    #     return self.env.ref(
    #         'kz_onedrive_connector.action_kz_onedrive_items'
    #     ).read()[0]

    @api.model
    def _cron_create_onedrive_to_odoo_approval_requests(self):
        """Discover OneDrive items and create approval requests.

        This method only discovers items and creates approval requests.
        It does not create Odoo Documents or download file contents.
        """

        enabled = self.env['ir.config_parameter'].sudo().get_param(
            'kz_onedrive_connector.scheduled_onedrive_to_odoo',
            'False',
        )

        if str(enabled).lower() not in ('true', '1', 'yes'):
            return

        configs = self.sudo().search([
            ('active', '=', True),
            ('connection_status', '=', 'connected'),
        ])

        Item = self.env['kz.onedrive.item'].sudo()
        Approval = self.env['kz.onedrive.sync.approval'].sudo()

        total_created = 0

        for config in configs:

            if not config.responsible_user_id:
                _logger.warning(
                    "Skipping OneDrive configuration %s: "
                    "no responsible user is configured.",
                    config.name,
                )
                continue

            visited_ids = set()

            def process_items(graph_items, parent_item_id=False,
                              parent_record=False):

                nonlocal total_created

                for graph_item in graph_items:

                    graph_id = graph_item.get('id')

                    if not graph_id or graph_id in visited_ids:
                        continue

                    visited_ids.add(graph_id)

                    item_type = Item._get_graph_item_type(graph_item)

                    if not item_type:
                        continue

                    existing_item = Item.with_context(
                        active_test=False
                    ).search([
                        ('config_id', '=', config.id),
                        ('item_id', '=', graph_id),
                    ], limit=1)

                    values = {
                        'name': graph_item.get('name') or 'Unnamed',
                        'item_id': graph_id,
                        'item_type': item_type,
                        'parent_item_id': parent_item_id or False,
                        'parent_item_ref': (
                            parent_record.id if parent_record else False
                        ),
                        'web_url': graph_item.get('webUrl'),
                        'size': graph_item.get('size', 0),
                        'modified_at': Item._convert_graph_datetime(
                            graph_item.get('lastModifiedDateTime')
                        ),
                        'mime_type': graph_item.get(
                            'file', {}
                        ).get('mimeType'),
                        'config_id': config.id,
                        'active': True,
                        'deletion_pending': False,
                        'deletion_detected_at': False,
                    }

                    # Inherit scope and ownership from the parent.
                    if parent_record:
                        values.update({
                            'document_scope': parent_record.document_scope,
                            'owner_user_id': (
                                parent_record.owner_user_id.id
                                if parent_record.document_scope == 'personal'
                                and parent_record.owner_user_id
                                else False
                            ),
                        })

                    if existing_item:
                        changed_values = {}

                        for field, value in values.items():
                            existing_value = existing_item[field]

                            # Compare Many2one fields using their record IDs.
                            if existing_item._fields[field].type == 'many2one':
                                existing_value = existing_value.id

                            if existing_value != value:
                                changed_values[field] = value

                        if changed_values:
                            existing_item.write(changed_values)

                        current_item = existing_item
                    else:
                        values['sync_status'] = 'pending'
                        current_item = Item.create(values)

                    # Root-level items are eligible immediately.
                    # Nested items wait until their parent has been
                    # imported into Odoo Documents.
                    parent_is_imported = (
                        not parent_item_id
                        or (
                            parent_record
                            and bool(parent_record.document_id)
                        )
                    )

                    if (
                        parent_is_imported
                        and not current_item.document_id
                    ):
                        source_key = (
                            'onedrive_to_odoo:'
                            f'config:{config.id}:item:{graph_id}'
                        )

                        existing_approval = Approval.search([
                            ('source_key', '=', source_key),
                        ], limit=1)

                        # Do not recreate pending, approved, rejected,
                        # completed, or failed requests.
                        if not existing_approval:
                            Approval.create({
                                'name': (
                                    f"Import OneDrive {item_type}: "
                                    f"{current_item.name}"
                                ),
                                'direction': 'onedrive_to_odoo',
                                'item_type': item_type,
                                'config_id': config.id,
                                'onedrive_item_id': current_item.id,
                                'responsible_user_id': (
                                    config.responsible_user_id.id
                                ),
                                'source_key': source_key,
                            })

                            total_created += 1

                    # Discover nested items recursively.
                    if item_type == 'folder':
                        children = list_all_item_children(
                            config,
                            graph_id,
                        )

                        process_items(
                            children,
                            graph_id,
                            current_item,
                        )

            try:
                root_items = list_all_root_items(config)

                process_items(root_items)

            except Exception:
                _logger.exception(
                    "OneDrive scheduled discovery failed for "
                    "configuration %s (ID: %s).",
                    config.name,
                    config.id,
                )
                continue

        _logger.info(
            "OneDrive to Odoo scheduled discovery created %s "
            "approval request(s).",
            total_created,
        )