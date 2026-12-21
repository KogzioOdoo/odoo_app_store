from odoo import fields, models,_ ,api
from odoo.exceptions import UserError
from ..services import graph_service
import base64

import hashlib
import logging

_logger = logging.getLogger(__name__)




class OneDriveMapping(models.Model):
    _name = 'kz.onedrive.mapping'
    _description = 'OneDrive Folder Mapping'
    _rec_name = 'name'

    name = fields.Char(
        string='Name',
        required=True,
    )

    config_id = fields.Many2one(
        'kz.onedrive.config',
        string='OneDrive Configuration',
        required=True,
        ondelete='cascade',
    )

    document_directory_id = fields.Many2one(
        'documents.document',
        string='Document Directory',
        required=True,
        ondelete='cascade',
    )

    onedrive_folder_id = fields.Char(
        string='OneDrive Folder ID',
    )
    onedrive_path = fields.Char(
        string='OneDrive Path',
    )
    folder_status = fields.Selection(
        [
            ('not_created', 'Not Created'),
            ('created', 'Created'),
        ],
        string='Folder Status',
        compute='_compute_folder_status',
    )

    company_id = fields.Many2one(
        'res.company',
        string='Company',
        required=True,
        default=lambda self: self.env.company,
    )

    active = fields.Boolean(
        string='Active',
        default=True,
    )
    responsible_user_id = fields.Many2one(
        'res.users',
        string='Responsible User',
        default=lambda self: self.env.user,
        domain=[('share', '=', False)],
        help='User responsible for this OneDrive mapping and its scheduled operations.',
    )

    @api.depends('onedrive_folder_id')
    def _compute_folder_status(self):
        for record in self:
            record.folder_status = (
                'created' if record.onedrive_folder_id else 'not_created'
            )

    def action_fetch_or_create_folder(self):
        """Fetch the mapped OneDrive folder or create it if it does not exist."""
        self.ensure_one()

        if self.onedrive_folder_id:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('OneDrive Folder'),
                    'message': _('The OneDrive folder is already linked.'),
                    'type': 'warning',
                    'sticky': False,
                },
            }

        if not self.config_id:
            raise UserError(_("Please select a OneDrive Configuration."))

        if not self.document_directory_id:
            raise UserError(_("Please select a Document Directory."))

        folder_name = self.document_directory_id.name

        if not folder_name:
            raise UserError(_("The selected Document Directory has no name."))

        # Check whether the folder already exists in OneDrive.
        folder = graph_service.find_folder(
            self.config_id,
            folder_name,
        )

        if folder:
            message = _(
                "The OneDrive folder '%s' was found and linked successfully."
            ) % folder_name

        else:
            # Folder does not exist, so create it.
            folder = graph_service.create_folder(
                self.config_id,
                folder_name,
            )

            message = _(
                "The OneDrive folder '%s' was created and linked successfully."
            ) % folder_name

        if not folder or not folder.get('id'):
            raise UserError(
                _("OneDrive did not return a valid folder ID.")
            )

        self.write({
            'onedrive_folder_id': folder.get('id'),
            'onedrive_path': (
                    folder.get('parentReference', {}).get('path', '')
                    + '/'
                    + folder.get('name', '')
            ),
        })

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('OneDrive Folder'),
                'message': message,
                'type': 'success',
                'sticky': False,
                'next': {
                    'type': 'ir.actions.client',
                    'tag': 'reload',
                },
            },
        }

    def _get_new_folders(self):
        """Return Odoo folders under the mapped directory
        that still need to be synchronized to OneDrive.
        """
        self.ensure_one()

        if not self.document_directory_id:
            return self.env['documents.document']

        Documents = self.env['documents.document']

        new_folders = self.env['documents.document']

        folders_to_check = self.document_directory_id

        while folders_to_check:
            current_folder = folders_to_check[0]
            folders_to_check -= current_folder

            child_folders = Documents.search([
                ('folder_id', '=', current_folder.id),
                ('type', '=', 'folder'),
                ('onedrive_item_id', '=', False),
            ])

            new_folders |= child_folders
            folders_to_check |= child_folders

        return new_folders

    def _sync_folder_to_onedrive(self, folder):
        """Create an Odoo folder in its corresponding OneDrive folder."""

        self.ensure_one()

        # The mapped root folder already exists in OneDrive.
        if folder.id == self.document_directory_id.id:
            return self._get_onedrive_folder_id()

        # Find the OneDrive parent where this folder must be created.
        parent_folder_id = self._get_document_onedrive_folder_id(folder)

        # Check whether this folder already exists there.
        existing_folder = graph_service.find_item_in_folder(
            self.config_id,
            parent_folder_id,
            folder.name,
        )

        if existing_folder:
            folder_id = existing_folder.get('id')
        else:
            new_folder = graph_service.create_folder_in_folder(
                self.config_id,
                parent_folder_id,
                folder.name,
            )

            folder_id = new_folder.get('id')

        if not folder_id:
            raise UserError(
                _(
                    "The OneDrive folder '%s' could not be created or found."
                )
                % folder.name
            )

        # Store the OneDrive folder ID on the Odoo folder.
        folder.write({
            'onedrive_item_id': folder_id,
            'onedrive_mapping_id': self.id,
            'onedrive_sync_status': 'synced',
            'onedrive_last_sync': fields.Datetime.now(),
            'onedrive_sync_error': False,
        })

        return folder_id

    def _get_new_documents(self):
        """Return all Odoo documents under the mapped directory
        that still need to be uploaded to OneDrive.
        """
        self.ensure_one()

        if not self.document_directory_id:
            return self.env['documents.document']

        Documents = self.env['documents.document']

        new_documents = self.env['documents.document']

        # Start with the mapped root directory.
        folders_to_check = self.document_directory_id

        while folders_to_check:
            current_folder = folders_to_check[0]
            folders_to_check -= current_folder

            # Find files directly inside the current folder.
            documents = Documents.search([
                ('folder_id', '=', current_folder.id),
                ('attachment_id', '!=', False),
                ('onedrive_item_id', '=', False),
            ])

            new_documents |= documents

            # Find child folders.
            child_folders = Documents.search([
                ('folder_id', '=', current_folder.id),
                ('type', '=', 'folder'),
            ])

            folders_to_check |= child_folders

        return new_documents

    def _get_synced_documents(self):
        """Return Odoo documents already linked to OneDrive."""
        self.ensure_one()

        if not self.document_directory_id:
            return self.env['documents.document']

        return self.env['documents.document'].search([
            ('folder_id', '=', self.document_directory_id.id),
            ('attachment_id', '!=', False),
            ('onedrive_item_id', '!=', False),
        ])

    def _get_updated_documents(self):
        """Return synced documents that need to be updated or recreated."""
        self.ensure_one()

        updated_documents = self.env['documents.document']

        documents = self._get_synced_documents()

        for document in documents:
            needs_update = True

            if document.onedrive_item_id:
                try:
                    graph_service.get_item_details(
                        self.config_id,
                        document.onedrive_item_id,
                    )
                except UserError:
                    needs_update = True

            if needs_update:
                updated_documents |= document

        return updated_documents

    def _update_document_in_onedrive(self, document):
        """Update an Odoo document in OneDrive.

        If the linked OneDrive file no longer exists, recreate it
        and store the new OneDrive item ID.

        If the OneDrive file is locked, keep the document pending
        and store the reason for retrying later.
        """
        self.ensure_one()

        if not document.attachment_id:
            raise UserError(
                _("The document '%s' does not have an attachment.")
                % document.name
            )

        folder_id = self._get_document_onedrive_folder_id(document)

        file_name = document.attachment_id.name

        content = base64.b64decode(
            self._get_document_file_content(document)
        )

        # Calculate the current content checksum.
        content_checksum = self._get_document_content_checksum(document)

        # First try the stored OneDrive Item ID.
        if document.onedrive_item_id:
            try:
                graph_service.get_item_details(
                    self.config_id,
                    document.onedrive_item_id,
                )

                # The item still exists, so update its content.
                try:
                    _logger.info(
                        "Updating OneDrive document: name=%s, item_id=%s, "
                        "mimetype=%s, mapping=%s",
                        document.name,
                        document.onedrive_item_id,
                        document.attachment_id.mimetype,
                        self.name,
                    )

                    graph_service.update_file(
                        self.config_id,
                        document.onedrive_item_id,
                        content,
                        document.attachment_id.mimetype,
                    )

                except UserError as error:
                    error_message = str(error)

                    if (
                            'resourceLocked' in error_message
                            or 'locked' in error_message.lower()
                    ):
                        document.write({
                            'onedrive_sync_status': 'pending',
                            'onedrive_sync_error': (
                                'OneDrive file is currently locked. '
                                'The update will be retried later.'
                            ),
                        })

                        _logger.warning(
                            "OneDrive document is locked: name=%s, item_id=%s",
                            document.name,
                            document.onedrive_item_id,
                        )

                        return 'locked'

                    raise

                document.write({
                    'onedrive_sync_status': 'synced',
                    'onedrive_sync_error': False,
                    'onedrive_last_sync': fields.Datetime.now(),
                    'onedrive_content_checksum': content_checksum,
                })

                return

            except UserError:
                # The stored OneDrive Item ID is no longer valid.
                # Continue below and look for the file by name.
                pass

        # The stored item does not exist anymore.
        # Search for the file in the mapped OneDrive folder.
        existing_item = graph_service.find_item_in_folder(
            self.config_id,
            folder_id,
            file_name,
        )

        if existing_item:
            # A matching file already exists in OneDrive.
            # Use its current Item ID.
            item_id = existing_item.get('id')

            if not item_id:
                raise UserError(
                    _("The OneDrive file '%s' does not have an item ID.")
                    % file_name
                )

            try:
                _logger.info(
                    "Updating OneDrive document: name=%s, item_id=%s, "
                    "mimetype=%s, mapping=%s",
                    document.name,
                    item_id,
                    document.attachment_id.mimetype,
                    self.name,
                )

                graph_service.update_file(
                    self.config_id,
                    item_id,
                    content,
                    document.attachment_id.mimetype,
                )

            except UserError as error:
                error_message = str(error)

                if (
                        'resourceLocked' in error_message
                        or 'locked' in error_message.lower()
                ):
                    document.write({
                        'onedrive_sync_status': 'pending',
                        'onedrive_sync_error': (
                            'OneDrive file is currently locked. '
                            'The update will be retried later.'
                        ),
                    })

                    _logger.warning(
                        "OneDrive document is locked: name=%s, item_id=%s",
                        document.name,
                        item_id,
                    )

                    return 'locked'

                raise

        else:
            # The Odoo document still exists, but its OneDrive file
            # has been deleted. Re-create it.
            new_item = graph_service.upload_file(
                self.config_id,
                folder_id,
                file_name,
                content,
            )

            item_id = new_item.get('id')

            if not item_id:
                raise UserError(
                    _(
                        "The OneDrive file '%s' was recreated, "
                        "but no OneDrive item ID was returned."
                    )
                    % file_name
                )

        # Store the current OneDrive Item ID and checksum.
        document.write({
            'onedrive_item_id': item_id,
            'onedrive_mapping_id': self.id,
            'onedrive_sync_status': 'synced',
            'onedrive_sync_error': False,
            'onedrive_last_sync': fields.Datetime.now(),
            'onedrive_content_checksum': content_checksum,
        })

    def action_update_documents_to_onedrive(self):
        """Update modified Odoo documents in OneDrive."""
        self.ensure_one()

        documents = self._get_updated_documents()

        for document in documents:
            self._update_document_in_onedrive(document)

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('OneDrive Sync'),
                'message': _('Updated documents were synchronized successfully.'),
                'type': 'success',
                'sticky': False,
            },
        }

    def _get_document_onedrive_folder_id(self, document):
        """Return the OneDrive parent folder ID for an Odoo document."""

        self.ensure_one()

        # The mapped Odoo root folder itself.
        # Documents directly inside this folder belong
        # to the mapped OneDrive folder.
        if document.id == self.document_directory_id.id:
            return self._get_onedrive_folder_id()

        parent_document = document.folder_id

        # If the document is directly under the mapped root,
        # use the mapped OneDrive folder.
        if not parent_document:
            return self._get_onedrive_folder_id()

        if parent_document.id == self.document_directory_id.id:
            return self._get_onedrive_folder_id()

        # If the parent Odoo folder is already linked
        # to OneDrive, use that OneDrive folder.
        if parent_document.onedrive_item_id:
            return parent_document.onedrive_item_id

        # Parent folder is not yet synchronized.
        # Create/synchronize the parent first.
        parent_folder_id = self._sync_folder_to_onedrive(
            parent_document
        )

        if not parent_folder_id:
            raise UserError(
                _(
                    "The OneDrive folder for '%s' could not be created."
                )
                % parent_document.name
            )

        return parent_folder_id

    def _get_onedrive_folder_id(self):
        """Return the OneDrive folder ID configured for this mapping."""
        self.ensure_one()

        if not self.onedrive_folder_id:
            raise UserError(
                _("Please fetch or create the OneDrive folder first.")
            )

        return self.onedrive_folder_id

    def _get_document_file_content(self, document):
        """Return the binary content of an Odoo document attachment."""
        self.ensure_one()

        if not document.attachment_id:
            raise UserError(
                _("The document '%s' does not have an attachment.")
                % document.name
            )

        attachment = document.attachment_id
        content = attachment.datas

        return content

    def _upload_document_to_onedrive(self, document):
        """Upload an Odoo document to the mapped OneDrive folder."""
        self.ensure_one()

        folder_id = self._get_document_onedrive_folder_id(document)

        content = base64.b64decode(
            self._get_document_file_content(document)
        )

        return graph_service.upload_file(
            self.config_id,
            folder_id,
            document.attachment_id.name,
            content,
        )

    def _get_document_content_checksum(self, document):
        """Return a checksum for the current Odoo document content."""
        self.ensure_one()

        content = self._get_document_file_content(document)

        if not content:
            return False

        return hashlib.sha256(
            base64.b64decode(content)
        ).hexdigest()

    def _sync_document_to_onedrive(self, document):
        """Upload an Odoo document and store its OneDrive item ID."""
        self.ensure_one()

        if document.onedrive_item_id:
            return False

        result = self._upload_document_to_onedrive(document)

        item_id = result.get('id')

        if not item_id:
            raise UserError(
                _("OneDrive upload succeeded, but no OneDrive item ID was returned.")
            )

        document.write({
            'onedrive_item_id': item_id,
            'onedrive_mapping_id': self.id,
            'onedrive_sync_status': 'synced',
            'onedrive_last_sync': fields.Datetime.now(),
            'onedrive_content_checksum': self._get_document_content_checksum(document),
        })

        return result

    def action_sync_documents_to_onedrive(self):
        """Sync new Odoo folders and documents to OneDrive."""
        self.ensure_one()

        # First create the required OneDrive folder hierarchy.
        folders = self._get_new_folders()

        for folder in folders:
            self._sync_folder_to_onedrive(folder)

        # Then upload files into their corresponding folders.
        documents = self._get_new_documents()

        for document in documents:
            self._sync_document_to_onedrive(document)

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('OneDrive Sync'),
                'message': _(
                    'New folders and documents were synchronized successfully.'
                ),
                'type': 'success',
                'sticky': False,
                'next': {
                    'type': 'ir.actions.client',
                    'tag': 'reload',
                },
            },
        }


    @api.model
    def _cron_create_odoo_to_onedrive_approval_requests(self):
        """
        Detect new Odoo folders and documents and create approval requests.

        This method only creates approval records.
        It does not create folders or upload files to OneDrive.
        """
        ICP = self.env['ir.config_parameter'].sudo()

        enabled = ICP.get_param(
            'kz_onedrive_connector.scheduled_odoo_to_onedrive',
            'False',
        )

        if enabled not in ('True', 'true', '1'):
            _logger.info(
                "Scheduled Odoo to OneDrive detection is disabled."
            )
            return

        Approval = self.env['kz.onedrive.sync.approval'].sudo()

        mappings = self.sudo().search([
            ('active', '=', True),
            ('config_id.active', '=', True),
        ])

        created_count = 0

        for mapping in mappings:
            # Do not create the mapped root folder automatically.
            # It must already be configured in OneDrive.
            if not mapping.onedrive_folder_id:
                _logger.warning(
                    "Skipping mapping %s: mapped OneDrive folder is missing.",
                    mapping.display_name,
                )
                continue

            responsible = (
                mapping.responsible_user_id
                or mapping.config_id.responsible_user_id
            )

            if not responsible:
                _logger.warning(
                    "Skipping mapping %s: no responsible user configured.",
                    mapping.display_name,
                )
                continue

            root_folder = mapping.document_directory_id

            # -------------------------------------------------
            # 1. Detect eligible folders (parent-first).
            # -------------------------------------------------
            folders = mapping._get_new_folders()

            for folder in folders:
                parent = folder.folder_id

                # Only request approval when the parent is either
                # the mapped root or already synced through this mapping.
                parent_ready = (
                    parent == root_folder
                    or (
                        parent
                        and parent.onedrive_item_id
                        and parent.onedrive_mapping_id == mapping
                    )
                )

                if not parent_ready:
                    continue

                source_key = (
                    f"odoo_to_onedrive:mapping:{mapping.id}:"
                    f"document:{folder.id}"
                )

                existing_request = Approval.search([
                    ('source_key', '=', source_key),
                ], limit=1)

                if existing_request:
                    continue

                Approval.create({
                    'name': _('Create OneDrive folder: %s') % folder.name,
                    'direction': 'odoo_to_onedrive',
                    'item_type': 'folder',
                    'config_id': mapping.config_id.id,
                    'mapping_id': mapping.id,
                    'document_id': folder.id,
                    'responsible_user_id': responsible.id,
                    'source_key': source_key,
                })

                created_count += 1

            # -------------------------------------------------
            # 2. Detect eligible documents.
            # -------------------------------------------------
            documents = mapping._get_new_documents()

            for document in documents:
                parent = document.folder_id

                parent_ready = (
                    parent == root_folder
                    or (
                        parent
                        and parent.onedrive_item_id
                        and parent.onedrive_mapping_id == mapping
                    )
                )

                if not parent_ready:
                    continue

                source_key = (
                    f"odoo_to_onedrive:mapping:{mapping.id}:"
                    f"document:{document.id}"
                )

                existing_request = Approval.search([
                    ('source_key', '=', source_key),
                ], limit=1)

                if existing_request:
                    continue

                Approval.create({
                    'name': _('Upload to OneDrive: %s') % document.name,
                    'direction': 'odoo_to_onedrive',
                    'item_type': 'file',
                    'config_id': mapping.config_id.id,
                    'mapping_id': mapping.id,
                    'document_id': document.id,
                    'responsible_user_id': responsible.id,
                    'source_key': source_key,
                })

                created_count += 1

        _logger.info(
            "Scheduled Odoo to OneDrive detection finished. "
            "Created %s approval request(s).",
            created_count,
        )

        return created_count
