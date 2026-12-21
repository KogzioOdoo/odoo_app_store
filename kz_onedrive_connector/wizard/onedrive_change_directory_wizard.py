# -*- coding: utf-8 -*-

from odoo import fields, models, _
from odoo.exceptions import UserError


class KzOnedriveChangeDirectoryWizard(models.TransientModel):
    _name = 'kz.onedrive.change.directory.wizard'
    _description = 'Change Document Directory'

    document_ids = fields.Many2many(
        'documents.document',
        'kz_onedrive_change_directory_rel',
        'wizard_id',
        'document_id',
        string='Documents',
        readonly=True,
    )

    directory_id = fields.Many2one(
        'documents.document',
        string='Directory',
        domain="[('type', '=', 'folder')]",
    )

    def action_apply(self):
        self.ensure_one()

        if not self.document_ids:
            raise UserError(
                _("Please select at least one document or directory.")
            )

        if not self.directory_id:
            raise UserError(
                _("Please select a directory.")
            )

        # Prevent moving a directory into itself.
        if self.directory_id in self.document_ids:
            raise UserError(
                _("A directory cannot be moved into itself.")
            )

        # Prevent moving a directory into one of its own children.
        for document in self.document_ids.filtered(
                lambda doc: doc.type == 'folder'
        ):
            child_directory = self.directory_id

            while child_directory:

                if child_directory.id == document.id:
                    raise UserError(
                        _("A directory cannot be moved into one of its own subdirectories.")
                    )

                child_directory = child_directory.folder_id

        # Move both files and directories.
        self.document_ids.write({
            'folder_id': self.directory_id.id,
        })

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Directory Changed'),
                'message': _(
                    '%s item(s) moved successfully.'
                ) % len(self.document_ids),
                'type': 'success',
                'sticky': False,
                'next': {
                    'type': 'ir.actions.act_window_close',
                },
            },
        }
    
    def action_open_wizard(self):
        self.ensure_one()

        return {
            'type': 'ir.actions.act_window',
            'name': _('Change Directory'),
            'res_model': 'kz.onedrive.change.directory.wizard',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }