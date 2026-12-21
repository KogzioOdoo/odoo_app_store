# -*- coding: utf-8 -*-

import base64

from odoo import fields, models, _
from odoo.exceptions import UserError, AccessError
from ..services.graph_service import upload_file


class KzOnedriveDirectoryFileUploadWizard(models.TransientModel):
    _name = 'kz.onedrive.directory.file.upload.wizard'
    _description = 'Upload File to OneDrive Directory'

    directory_id = fields.Many2one(
        'kz.onedrive.document.directory',
        string='Directory',
        required=True,
        readonly=True,
    )

    file = fields.Binary(
        string='File',
        required=True,
    )

    file_name = fields.Char(
        string='File Name',
        required=True,
    )

    def action_upload(self):
        self.ensure_one()

        if not self.directory_id:
            raise UserError(
                _("No directory was selected.")
            )
        directory = self.directory_id

        is_admin = directory._is_directory_admin()
        is_responsible = directory._is_config_responsible(
            directory.config_id
        )

        if directory.document_scope == 'company':
            if not (is_admin or is_responsible):
                raise AccessError(
                    _("Only the configured Responsible user or a System Administrator can upload files into Company directories.")
                )

        elif directory.document_scope == 'personal':
            if not (
                    is_admin
                    or directory.owner_user_id.id == self.env.uid
            ):
                raise AccessError(
                    _("You can upload files only into your own Personal directories.")
                )

        else:
            raise UserError(
                _("The directory has an invalid document scope.")
            )

        if not self.file:
            raise UserError(
                _("Please select a file.")
            )

        if not self.file_name:
            raise UserError(
                _("Please provide a file name.")
            )



        config = self.directory_id.config_id
        if not config:
            raise UserError(
                _("No OneDrive configuration is linked to this directory.")
            )

        Documents = self.env['documents.document']

        parent_document_folder = Documents.search([
            ('type', '=', 'folder'),
            ('onedrive_directory_id', '=', directory.id),
        ], limit=1)

        if not parent_document_folder:
            raise UserError(
                _("The corresponding Odoo Documents folder was not found. Please check the directory synchronization.")
            )

        # PERSONAL DIRECTORY: UPLOAD TO ODOO ONLY
        if directory.document_scope == 'personal':
            import mimetypes

            mimetype = (
                mimetypes.guess_type(self.file_name)[0]
                or 'application/octet-stream'
            )

            attachment = self.env['ir.attachment'].create({
                'name': self.file_name,
                'datas': self.file,
                'mimetype': mimetype,
                'res_model': 'documents.document',
                'res_id': 0,
            })

            document = Documents.create({
                'name': self.file_name,
                'type': 'binary',
                'attachment_id': attachment.id,
                'folder_id': parent_document_folder.id,
                'owner_id': directory.owner_user_id.id,
                'onedrive_directory_id': directory.id,
                'onedrive_item_id': False,
                'onedrive_sync_status': 'pending',
                'onedrive_last_sync': False,
            })

            attachment.write({
                'res_id': document.id,
            })

            directory._apply_documents_folder_access(document)

            return {
                'type': 'ir.actions.act_window',
                'name': _('Personal Files'),
                'res_model': 'documents.document',
                'view_mode': 'kanban',
                'view_id': self.env.ref(
                    'kz_onedrive_connector.view_kz_personal_document_kanban'
                ).id,
                'domain': [
                    ('folder_id', '=', parent_document_folder.id),
                    ('type', '=', 'binary'),
                ],
                'context': {
                    'default_folder_id': parent_document_folder.id,
                    'documents_init_folder_id': parent_document_folder.id,
                },
            }

        folder_id = directory.onedrive_item_id.item_id

        if not folder_id:
            raise UserError(
                _("This Company directory is not linked to a OneDrive folder.")
            )


        try:
            content = base64.b64decode(self.file)

            result = upload_file(
                config,
                folder_id,
                self.file_name,
                content,
            )

        except Exception as error:
            raise UserError(
                _("Failed to upload the file to OneDrive:\n%s")
                % str(error)
            )

        if not result or not result.get('id'):
            raise UserError(
                _("OneDrive did not return a valid file ID.")
            )

        item_model = self.env['kz.onedrive.item']

        item = item_model.search([
            ('item_id', '=', result['id']),
            ('config_id', '=', config.id),
        ], limit=1)

        values = {
            'name': result.get('name', self.file_name),
            'item_id': result['id'],
            'item_type': 'file',
            'parent_item_id': folder_id,
            'web_url': result.get('webUrl'),
            'size': result.get('size', 0),
            'mime_type': result.get('file', {}).get('mimeType'),
            'config_id': config.id,
            'active': True,
            'sync_status': 'synced',
            'sync_error': False,
            'last_sync_at': fields.Datetime.now(),
        }

        if result.get('lastModifiedDateTime'):
            values['modified_at'] = item_model._convert_graph_datetime(
                result.get('lastModifiedDateTime')
            )

        if item:
            item.write(values)
        else:
            item = item_model.create(values)

        # ---------------------------------------------------------
        # CREATE ODOO ATTACHMENT
        # ---------------------------------------------------------

        attachment = self.env['ir.attachment'].create({
            'name': self.file_name,
            'res_model': 'kz.onedrive.item',
            'res_id': item.id,
            'datas': self.file,
            'mimetype': (
                    result.get('file', {}).get('mimeType')
                    or 'application/octet-stream'
            ),
        })

        item.write({
            'attachment_id': attachment.id,
        })

        # ---------------------------------------------------------
        # CREATE ODOO DOCUMENT
        # ---------------------------------------------------------

        document = Documents.create({
            'name': self.file_name,
            'type': 'binary',
            'attachment_id': attachment.id,
            'folder_id': parent_document_folder.id,
            'owner_id': (
                directory.config_id.responsible_user_id.id
                if directory.document_scope == 'company'
                else directory.owner_user_id.id
            ),
            'onedrive_directory_id': directory.id,
            'onedrive_item_id': item.item_id,
            'onedrive_sync_status': 'synced',
            'onedrive_last_sync': fields.Datetime.now(),
        })

        directory._apply_documents_folder_access(document)

        item.write({
            'document_id': document.id,
        })

        # ---------------------------------------------------------
        # OPEN FILES
        # ---------------------------------------------------------

        return {
            'type': 'ir.actions.act_window',
            'name': _('Files'),
            'res_model': 'kz.onedrive.item',
            'view_mode': 'kanban,list,form',
            'domain': [
                ('parent_item_id', '=', folder_id),
                ('active', '=', True),
                ('item_type', '=', 'file'),
            ],
            'target': 'current',
        }