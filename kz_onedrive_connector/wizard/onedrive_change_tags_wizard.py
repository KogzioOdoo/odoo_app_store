# -*- coding: utf-8 -*-

from odoo import fields, models, _
from odoo.exceptions import UserError


class KzOnedriveChangeTagsWizard(models.TransientModel):
    _name = 'kz.onedrive.change.tags.wizard'
    _description = 'Change Document Tags'

    document_ids = fields.Many2many(
        'documents.document',
        string='Documents',
        readonly=True,
    )

    tag_ids = fields.Many2many(
        'documents.tag',
        string='Tags',
    )

    def action_open_wizard(self):
        self.ensure_one()

        return {
            'type': 'ir.actions.act_window',
            'name': _('Change Tags'),
            'res_model': 'kz.onedrive.change.tags.wizard',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def action_apply(self):
        self.ensure_one()

        if not self.document_ids:
            raise UserError(
                _("Please select at least one document.")
            )

        if not self.tag_ids:
            raise UserError(
                _("Please select at least one tag.")
            )

        # Replace the existing tags with the selected tags.
        self.document_ids.write({
            'tag_ids': [(6, 0, self.tag_ids.ids)],
        })

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Tags Updated'),
                'message': _(
                    '%s document(s) updated successfully.'
                ) % len(self.document_ids),
                'type': 'success',
                'sticky': False,
                'next': {
                    'type': 'ir.actions.act_window_close',
                },
            },
        }