# -*- coding: utf-8 -*-

from random import randint

from odoo import fields, models,api


class KzOneDriveDocumentDirectoryTag(models.Model):
    _name = 'kz.onedrive.document.directory.tag'
    _description = 'OneDrive Document Directory Tag'
    _order = 'sequence, name'

    @api.model
    def _get_default_color(self):
        return randint(1, 11)

    name = fields.Char(
        string='Name',
        required=True,
    )

    sequence = fields.Integer(
        string='Sequence',
        default=10,
    )

    color = fields.Integer(
        string='Color',
        default=_get_default_color,
    )

    directory_ids = fields.Many2many(
        'kz.onedrive.document.directory',
        'kz_onedrive_directory_tag_rel',
        'tag_id',
        'directory_id',
        string='Directories',
    )