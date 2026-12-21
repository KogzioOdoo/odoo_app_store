# -*- coding: utf-8 -*-

from odoo import fields, models


class MailThread(models.AbstractModel):
    _inherit = 'mail.thread'

    onedrive_item_ids = fields.One2many(
        'kz.onedrive.item',
        'res_id',
        string='OneDrive Documents',
        domain=[
            ('res_model', '=', 'mail.thread'),
            ('item_type', '=', 'file'),
        ],
    )