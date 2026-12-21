# -*- coding: utf-8 -*-

from odoo import fields, models, _
from odoo.exceptions import UserError

import mimetypes

from ..services import graph_service
import io
import zipfile
import base64


class DocumentsDocument(models.Model):
    _inherit = 'documents.document'

    onedrive_item_id = fields.Char(
        string='OneDrive Item ID',
        index=True,
    )

    onedrive_mapping_id = fields.Many2one(
        'kz.onedrive.mapping',
        string='OneDrive Mapping',
        ondelete='set null',
    )

    onedrive_directory_id = fields.Many2one(
        'kz.onedrive.document.directory',
        string='OneDrive Directory',
        ondelete='set null',
    )
    directory_tag_ids = fields.Many2many(
        'kz.onedrive.document.directory.tag',
        related='onedrive_directory_id.tag_ids',
        string='Directory Tags',
        readonly=True,
    )

    onedrive_sync_status = fields.Selection(
        [
            ('pending', 'Pending'),
            ('synced', 'Synced'),
            ('failed', 'Failed'),
        ],
        string='OneDrive Sync Status',
        default='pending',
    )

    onedrive_last_sync = fields.Datetime(
        string='Last OneDrive Sync',
    )

    onedrive_content_checksum = fields.Char(
        string='OneDrive Content Checksum',
    )

    onedrive_sync_error = fields.Text(
        string='OneDrive Sync Error',
        readonly=True,
    )


    # ---------------------------------------------------------
    # VIEW
    # ---------------------------------------------------------

    def action_view_document(self):
        """Open the document using the existing OneDrive preview wizard."""
        self.ensure_one()

        if not self.attachment_id:
            raise UserError(
                _("This document does not have an attachment.")
            )

        attachment = self.attachment_id

        mime_type = (
            attachment.mimetype
            if attachment.mimetype
               and attachment.mimetype != 'application/octet-stream'
            else False
        )

        if not mime_type:
            guessed, _encoding = mimetypes.guess_type(
                self.name or attachment.name or ''
            )
            mime_type = guessed or 'application/octet-stream'

        name = (self.name or attachment.name or '').lower()

        if mime_type.startswith('image/') or name.endswith((
                '.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.svg',
        )):
            preview_kind = 'image'

        elif mime_type == 'application/pdf' or name.endswith('.pdf'):
            preview_kind = 'pdf'

        elif mime_type.startswith('audio/') or name.endswith((
                '.mp3', '.wav', '.ogg', '.m4a', '.aac', '.flac',
        )):
            preview_kind = 'audio'

        elif mime_type.startswith('video/') or name.endswith((
                '.mp4', '.webm', '.ogg', '.mov', '.mkv',
        )):
            preview_kind = 'video'

        elif (
                mime_type in (
                'text/csv',
                'application/csv',
                'text/comma-separated-values',
        )
                or name.endswith('.csv')
        ):
            preview_kind = 'csv'

        elif mime_type.startswith('text/') or name.endswith((
                '.txt', '.log', '.md', '.json', '.xml',
                '.sql', '.py', '.js', '.css',
        )):
            preview_kind = 'text'

        elif mime_type in (
                'application/msword',
                'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                'application/vnd.ms-excel',
                'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                'application/vnd.ms-powerpoint',
                'application/vnd.openxmlformats-officedocument.presentationml.presentation',
                'application/rtf',
        ) or name.endswith((
                '.doc', '.docx', '.xls', '.xlsx',
                '.ppt', '.pptx', '.rtf',
        )):
            preview_kind = 'office'

        else:
            preview_kind = 'unsupported'

        if attachment.mimetype != mime_type:
            attachment.sudo().write({
                'mimetype': mime_type,
            })

        office_preview_url = False

        # If this Odoo document is linked to a OneDrive item,
        # use Microsoft Graph Office preview for Office files.
        if (
                preview_kind == 'office'
                and self.onedrive_item_id
        ):
            onedrive_item = self.env['kz.onedrive.item'].search([
                ('item_id', '=', self.onedrive_item_id),
                ('active', '=', True),
            ], limit=1)

            if onedrive_item and onedrive_item.config_id:

                try:
                    preview = graph_service.create_item_preview(
                        onedrive_item.config_id,
                        onedrive_item.item_id,
                    )

                    office_preview_url = (
                            preview.get('getUrl')
                            or False
                    )

                    if (
                            office_preview_url
                            and 'nb=' not in office_preview_url
                    ):
                        office_preview_url = (
                            f'{office_preview_url}'
                            f'{"&" if "?" in office_preview_url else "?"}'
                            f'nb=true'
                        )

                except UserError:
                    office_preview_url = False

        wizard = self.env[
            'kz.onedrive.file.preview.wizard'
        ].create({
            'file_url': (
                f'/web/content/{attachment.id}?download=false'
            ),
            'mime_type': mime_type,
            'file_name': self.name or attachment.name,
            'preview_kind': preview_kind,
            'office_preview_url': office_preview_url,
        })

        return {
            'type': 'ir.actions.act_window',
            'res_model': 'kz.onedrive.file.preview.wizard',
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
        }
    # ---------------------------------------------------------
    # DOWNLOAD
    # ---------------------------------------------------------

    def action_download_document(self):
        """Download the document attachment."""

        self.ensure_one()

        if not self.attachment_id:
            raise UserError(
                _("This document does not have an attachment.")
            )

        return {
            'type': 'ir.actions.act_url',
            'url': (
                '/web/content/%s?download=true'
                % self.attachment_id.id
            ),
            'target': 'self',
        }

    # ---------------------------------------------------------
    # SHARE
    # ---------------------------------------------------------

    def action_share_document(self):
        """Open the document sharing wizard."""

        self.ensure_one()

        if not self.attachment_id:
            raise UserError(
                _("This document does not have an attachment.")
            )

        return {
            'type': 'ir.actions.act_window',
            'name': _('Share Document'),
            'res_model': 'kz.onedrive.document.share.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_document_id': self.id,
            },
        }


    def action_open_personal_folder(self):
        """Open a Personal Documents subfolder in the custom Files kanban."""

        self.ensure_one()

        if self.type != 'folder':
            raise UserError(
                _("This action is only available for directories.")
            )

        return {
            'type': 'ir.actions.act_window',
            'name': self.name,
            'res_model': 'documents.document',
            'view_mode': 'kanban',
            'view_id': self.env.ref(
                'kz_onedrive_connector.view_kz_personal_document_kanban'
            ).id,
            'domain': [
                ('folder_id', '=', self.id),
            ],
            'context': {
                'default_folder_id': self.id,
            },
        }


    # ---------------------------------------------------------
    # ARCHIVE / DELETE FROM ONEDRIVE
    # ---------------------------------------------------------
    # ---------------------------------------------------------
    # DIRECTORY DOWNLOAD
    # ---------------------------------------------------------

    def action_download_directory(self):
        """Download all files inside the directory as a ZIP file."""

        self.ensure_one()

        if self.type != 'folder':
            raise UserError(
                _("This action is only available for directories.")
            )

        documents = self.env['documents.document'].search([
            ('folder_id', 'child_of', self.id),
            ('type', '=', 'binary'),
            ('attachment_id', '!=', False),
        ])

        if not documents:
            raise UserError(
                _("This directory does not contain any files.")
            )



        zip_buffer = io.BytesIO()

        with zipfile.ZipFile(
                zip_buffer,
                'w',
                zipfile.ZIP_DEFLATED,
        ) as zip_file:

            for document in documents:

                if not document.attachment_id:
                    continue

                content = document.attachment_id.raw

                if not content:
                    continue

                zip_file.writestr(
                    document.name or document.attachment_id.name,
                    content,
                )

        zip_buffer.seek(0)

        attachment = self.env['ir.attachment'].create({
            'name': '%s.zip' % (self.name or 'directory'),
            'type': 'binary',
            'datas': base64.b64encode(zip_buffer.read()),
            'mimetype': 'application/zip',
            'res_model': 'documents.document',
            'res_id': self.id,
        })

        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content/%s?download=true' % attachment.id,
            'target': 'self',
        }

    # ---------------------------------------------------------
    # DIRECTORY SHARE
    # ---------------------------------------------------------

    def action_share_directory(self):
        """Open the document sharing wizard for a Documents folder."""

        self.ensure_one()

        if self.type != 'folder':
            raise UserError(
                _("This action is only available for directories.")
            )

        return {
            'type': 'ir.actions.act_window',
            'name': _('Share Directory'),
            'res_model': 'kz.onedrive.document.share.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_document_id': self.id,
            },
        }

    def action_archive(self):
        """Delete linked OneDrive items when Odoo documents are archived."""

        OneDriveItem = self.env['kz.onedrive.item']

        for document in self:

            if not document.onedrive_item_id:
                continue

            item_id = document.onedrive_item_id

            onedrive_item = OneDriveItem.with_context(
                active_test=False
            ).search([
                ('item_id', '=', item_id),
            ], limit=1)

            if onedrive_item:

                config = onedrive_item.config_id

                if config:
                    graph_service.delete_item(
                        config,
                        item_id,
                    )

                onedrive_item.write({
                    'active': False,
                    'deletion_pending': False,
                    'deletion_detected_at': False,
                    'document_id': False,
                })

            document.write({
                'onedrive_item_id': False,
                'onedrive_mapping_id': False,
                'onedrive_sync_status': 'pending',
                'onedrive_sync_error': False,
            })

        return super().action_archive()