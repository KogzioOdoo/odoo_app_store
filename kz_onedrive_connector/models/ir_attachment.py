# -*- coding: utf-8 -*-

from odoo import models, api

from ..services.graph_service import (
    find_folder,
    create_folder,
    upload_file,
)
import base64
import re


class IrAttachment(models.Model):
    _inherit = 'ir.attachment'

    def _get_safe_onedrive_folder_name(self, name):
        """Convert a business record name into a valid OneDrive folder name."""
        return re.sub(r'[\\/:*?"<>|]', '_', name or '').strip()

    def _is_business_record_attachment(self):
        """Return True when the attachment belongs to an Odoo business record."""
        self.ensure_one()

        return bool(
            self.res_model
            and self.res_id
            and not self.res_field
            and self.res_model not in (
                'kz.onedrive.item',
                'documents.document',
                'kz.onedrive.directory.file.upload.wizard',
            )
        )

    def _sync_business_record_attachment(self):
        """Upload a business-record attachment and link it to Odoo Documents."""
        self.ensure_one()

        if not self._is_business_record_attachment():
            return

        folder = self._get_business_record_onedrive_folder()

        if not folder:
            return

        config = folder.config_id

        if not self.datas:
            return

        # Find an existing OneDrive item for this attachment.
        OneDriveItem = self.env['kz.onedrive.item']

        onedrive_item = OneDriveItem.search([
            ('attachment_id', '=', self.id),
            ('config_id', '=', config.id),
            ('res_model', '=', self.res_model),
            ('res_id', '=', self.res_id),
            ('item_type', '=', 'file'),
            ('parent_item_id', '=', folder.item_id),
        ], limit=1)

        # Upload and create the OneDrive item only when it does not exist.
        if not onedrive_item:
            content = base64.b64decode(self.datas)

            graph_item = upload_file(
                config,
                folder.item_id,
                self.name,
                content,
            )

            onedrive_item = OneDriveItem._create_from_onedrive_sync([{
                'name': graph_item.get('name'),
                'item_id': graph_item.get('id'),
                'item_type': 'file',
                'parent_item_id': folder.item_id,
                'web_url': graph_item.get('webUrl'),
                'size': graph_item.get('size', 0),
                'mime_type': self.mimetype,
                'config_id': config.id,
                'attachment_id': self.id,
                'res_model': self.res_model,
                'res_id': self.res_id,
                'active': True,
                'sync_status': 'synced',
            }])

        # Create or reuse the corresponding Odoo Documents record.
        if folder.document_id and onedrive_item:
            Documents = self.env['documents.document']

            document = Documents.search([
                ('onedrive_item_id', '=', onedrive_item.item_id),
            ], limit=1)

            if not document:
                document = Documents.search([
                    ('attachment_id', '=', self.id),
                ], limit=1)

            document_values = {
                'name': self.name,
                'attachment_id': self.id,
                'folder_id': folder.document_id.id,
                'onedrive_item_id': onedrive_item.item_id,
                'onedrive_sync_status': 'synced',
            }

            if document:
                document.write(document_values)
            else:
                document = Documents.create(document_values)

            # Link the OneDrive item to its Documents record.
            onedrive_item.document_id = document.id

    def _get_business_record_onedrive_folder(self):
        """Find or create the OneDrive folder for this business record."""
        self.ensure_one()

        if not self._is_business_record_attachment():
            return self.env['kz.onedrive.item']

        # Get the OneDrive configuration.
        config = self.env['kz.onedrive.config'].search([
            ('active', '=', True),
            ('company_id', '=', self.env.company.id),
        ], limit=1)

        if not config:
            return self.env['kz.onedrive.item']

        # Get the business record.
        record = self.env[self.res_model].browse(self.res_id)

        if not record.exists():
            return self.env['kz.onedrive.item']

        # Use the business record display name as folder name.
        folder_name = self._get_safe_onedrive_folder_name(
            record.display_name
        )

        # Check whether the folder already exists in OneDrive root.
        graph_folder = find_folder(
            config,
            folder_name,
        )

        # Create the folder if it does not exist.
        if not graph_folder:
            graph_folder = create_folder(
                config,
                folder_name,
            )

        # Find the corresponding Odoo OneDrive item.
        folder = self.env['kz.onedrive.item'].search([
            ('item_id', '=', graph_folder.get('id')),
            ('config_id', '=', config.id),
        ], limit=1)

        # Create Odoo folder record if necessary.
        if not folder:
            folder = self.env['kz.onedrive.item']._create_from_onedrive_sync([{
                'name': graph_folder.get('name'),
                'item_id': graph_folder.get('id'),
                'item_type': 'folder',
                'parent_item_id': (
                    graph_folder
                    .get('parentReference', {})
                    .get('id')
                ),
                'web_url': graph_folder.get('webUrl'),
                'config_id': config.id,
                'active': True,
                'res_model': self.res_model,
                'res_id': self.res_id,
                'sync_status': 'synced',
            }])

        return folder

    @api.model_create_multi
    def create(self, vals_list):

        attachments = super().create(vals_list)

        # Do not automatically trigger OneDrive synchronization
        # when the attachment was created by our explicit
        # Chatter upload flow.
        if not self.env.context.get('skip_onedrive_sync'):

            for attachment in attachments:
                attachment._sync_business_record_attachment()

        return attachments