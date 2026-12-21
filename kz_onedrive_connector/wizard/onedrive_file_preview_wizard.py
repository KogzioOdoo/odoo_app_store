# -*- coding: utf-8 -*-
from odoo import fields, models


class KzOnedriveFilePreviewWizard(models.TransientModel):
    _name = 'kz.onedrive.file.preview.wizard'
    _description = 'OneDrive File Preview'

    file_url = fields.Char(
        string='File URL',
        readonly=True,
    )
    mime_type = fields.Char(
        string='MIME Type',
    )
    file_name = fields.Char(
        string='File Name',
    )
    preview_kind = fields.Selection(
        [
            ('image', 'Image'),
            ('pdf', 'PDF'),
            ('audio', 'Audio'),
            ('video', 'Video'),
            ('csv', 'CSV'),
            ('text', 'Text'),
            ('office', 'Office'),
            ('unsupported', 'Unsupported'),
        ],
        string='Preview Kind',
        default='unsupported',
    )
    office_preview_url = fields.Char(
        string='Office Preview URL',
        readonly=True,
    )
