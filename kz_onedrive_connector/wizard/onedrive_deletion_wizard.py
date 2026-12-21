
# -*- coding: utf-8 -*-

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError


class OneDriveDeletionWizard(models.TransientModel):
    _name = 'kz.onedrive.deletion.wizard'
    _description = 'OneDrive Deletion Confirmation'

    item_id = fields.Many2one(
        'kz.onedrive.item',
        string='OneDrive Item',
        required=True,
        readonly=True,
    )

    file_path = fields.Char(
        string='OneDrive Path',
        compute='_compute_file_path',
    )

    message = fields.Text(
        string='Message',
        compute='_compute_message',
    )

    refresh_sequence = fields.Boolean(
        string='Refresh Sequence',
        default=False,
    )

    @api.depends('item_id')
    def _compute_file_path(self):
        for wizard in self:
            wizard.file_path = (
                wizard.item_id._get_onedrive_item_path()
                if wizard.item_id
                else False
            )

    @api.depends('file_path')
    def _compute_message(self):
        for wizard in self:
            if wizard.file_path:
                wizard.message = (
                    "The following item was deleted from OneDrive:\n\n"
                    "%s\n\n"
                    "Do you also want to delete it from Odoo Documents?"
                ) % wizard.file_path
            else:
                wizard.message = False

    def _check_deletion_permission(self):
        self.ensure_one()

        item = self.item_id

        if not item:
            raise UserError("The OneDrive item could not be found.")

        if not item.active or not item.deletion_pending:
            raise UserError(
                "This deletion request is no longer active. "
                "Please refresh the OneDrive items."
            )

        permissions = item._get_refresh_permissions(item.config_id)

        if not item._can_detect_refresh_deletion(item, permissions):
            raise AccessError(
                "You are not authorized to manage the deletion of this "
                "OneDrive item."
            )

        return item

    def _get_next_refresh_wizard_action(self, config):
        item_model = self.env['kz.onedrive.item']

        pending_items = item_model.sudo().with_context(
            active_test=False
        ).search([
            ('config_id', '=', config.id),
            ('deletion_pending', '=', True),
            ('active', '=', True),
        ], order='deletion_detected_at, id')

        permissions = item_model._get_refresh_permissions(config)

        next_item = pending_items.filtered(
            lambda item: item_model._can_detect_refresh_deletion(
                item, permissions
            )
        )[:1]

        if next_item:
            wizard = self.create({
                'item_id': next_item.id,
                'refresh_sequence': True,
            })

            return {
                'type': 'ir.actions.act_window',
                'name': 'OneDrive Item Deleted',
                'res_model': 'kz.onedrive.deletion.wizard',
                'res_id': wizard.id,
                'view_mode': 'form',
                'target': 'new',
            }

        return self.env.ref(
            'kz_onedrive_connector.action_kz_onedrive_items'
        ).sudo().read()[0]

    def _get_after_deletion_action(self, config):
        self.ensure_one()

        if self.refresh_sequence:
            return self._get_next_refresh_wizard_action(config)

        action = self.env.ref(
            'kz_onedrive_connector.action_kz_onedrive_items'
        ).sudo()

        return action.read()[0]

    def action_confirm_delete(self):
        """Delete the OneDrive item and its linked Odoo document."""
        self.ensure_one()

        # Validate deletion permission using the logged-in user.
        item = self._check_deletion_permission()
        config = item.config_id

        # Elevate only when accessing linked Documents records.
        item_sudo = item.sudo()

        if item_sudo.document_id:
            document = item_sudo.document_id.sudo()
            attachment = document.attachment_id.sudo()

            document.unlink()

            if attachment and attachment.exists():
                attachment.unlink()

        elif item_sudo.attachment_id:
            attachment = item_sudo.attachment_id.sudo()

            if attachment.exists():
                attachment.unlink()

        # Keep the OneDrive item update under the original user's permissions.
        item.write({
            'active': False,
            'deletion_pending': False,
            'deletion_detected_at': False,
            'document_id': False,
            'attachment_id': False,
        })

        return self._get_after_deletion_action(config)

    def action_keep_in_odoo(self):
        """Keep the Odoo document but remove the OneDrive item from the sync view."""
        self.ensure_one()

        item = self._check_deletion_permission()
        config = item.config_id

        item.write({
            'active': False,
            'deletion_pending': False,
            'deletion_detected_at': False,
        })

        return self._get_after_deletion_action(config)
