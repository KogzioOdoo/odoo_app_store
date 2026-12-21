# -*- coding: utf-8 -*-

import base64
import io
import zipfile

from odoo import fields, models, _
from odoo.exceptions import UserError


class KzOnedriveBulkDocumentDownloadWizard(models.TransientModel):
    _name = 'kz.onedrive.bulk.document.download.wizard'
    _description = 'Download Documents as ZIP'

    document_ids = fields.Many2many(
        'documents.document',
        'kz_onedrive_bulk_download_rel',
        'wizard_id',
        'document_id',
        string='Documents',
        readonly=True,
    )

    zip_file = fields.Binary(
        string='ZIP File',
        readonly=True,
        attachment=False,
    )

    zip_filename = fields.Char(
        string='ZIP Filename',
        readonly=True,
    )

    def _collect_documents(self, documents):
        """Collect files recursively from selected documents/folders."""

        result = self.env['documents.document']

        for document in documents:

            # -------------------------------------------------
            # FILE
            # -------------------------------------------------

            if document.type != 'folder':
                result |= document
                continue

            # -------------------------------------------------
            # FOLDER
            # -------------------------------------------------

            children = self.env['documents.document'].search([
                ('folder_id', '=', document.id),
            ])

            result |= self._collect_documents(children)

        return result

    def action_prepare_zip(self):
        self.ensure_one()

        if not self.document_ids:
            raise UserError(
                _("Please select at least one document or folder.")
            )

        # ---------------------------------------------------------
        # COLLECT FILES
        # ---------------------------------------------------------

        documents = self._collect_documents(self.document_ids)

        if not documents:
            raise UserError(
                _("None of the selected folders contain downloadable files.")
            )

        # ---------------------------------------------------------
        # CREATE ZIP IN MEMORY
        # ---------------------------------------------------------

        zip_buffer = io.BytesIO()

        with zipfile.ZipFile(
            zip_buffer,
            'w',
            zipfile.ZIP_DEFLATED,
        ) as zip_file:

            added_files = 0

            for document in documents:

                if not document.attachment_id:
                    continue

                attachment = document.attachment_id

                if not attachment.datas:
                    continue

                filename = document.name or attachment.name

                zip_file.writestr(
                    filename,
                    base64.b64decode(attachment.datas),
                )

                added_files += 1

        if not added_files:
            raise UserError(
                _("None of the selected documents have downloadable files.")
            )

        # ---------------------------------------------------------
        # STORE ZIP ONLY IN TRANSIENT WIZARD
        # ---------------------------------------------------------

        zip_buffer.seek(0)

        self.write({
            'zip_file': base64.b64encode(
                zip_buffer.read()
            ),
            'zip_filename': 'documents.zip',
        })

        # ---------------------------------------------------------
        # DOWNLOAD
        # ---------------------------------------------------------

        return {
            'type': 'ir.actions.act_url',
            'url': (
                '/web/content?model=%s'
                '&id=%s'
                '&field=zip_file'
                '&filename=%s'
                '&download=true'
            ) % (
                self._name,
                self.id,
                self.zip_filename,
            ),
            'target': 'self',
        }