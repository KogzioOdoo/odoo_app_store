# -*- coding: utf-8 -*-

from odoo import api, fields, models, _
from odoo.exceptions import UserError, AccessError
from ..services.graph_service import (
    create_folder,
    create_folder_in_folder,
)
import logging

_logger = logging.getLogger(__name__)


class KzOnedriveDocumentDirectory(models.Model):
    _name = 'kz.onedrive.document.directory'
    _description = 'OneDrive Document Directory'
    _parent_store = True
    _order = 'name'

    name = fields.Char(
        string='Directory Name',
        required=True,
    )

    parent_id = fields.Many2one(
        'kz.onedrive.document.directory',
        string='Parent Directory',
        index=True,
        ondelete='cascade',
    )

    parent_path = fields.Char(
        index=True,
    )

    child_ids = fields.One2many(
        'kz.onedrive.document.directory',
        'parent_id',
        string='Sub-directories',
    )
    tag_ids = fields.Many2many(
        'kz.onedrive.document.directory.tag',
        'kz_onedrive_directory_tag_rel',
        'directory_id',
        'tag_id',
        string='Tags',
    )

    config_id = fields.Many2one(
        'kz.onedrive.config',
        string='OneDrive Configuration',
        required=True,
        ondelete='cascade',
    )

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        if 'config_id' in fields_list and not values.get('config_id'):
            config = self.env['kz.onedrive.config'].search([
                ('company_id', '=', self.env.company.id),
                ('active', '=', True),
            ], limit=1)
            if config:
                values['config_id'] = config.id
        return values

    onedrive_item_id = fields.Many2one(
        'kz.onedrive.item',
        string='OneDrive Folder',
        domain="[('item_type', '=', 'folder')]",
        ondelete='set null',
    )

    active = fields.Boolean(
        default=True,
    )

    file_count = fields.Integer(
        string='Files',
        compute='_compute_file_count',
    )

    subdirectory_count = fields.Integer(
        string='Sub-directories',
        compute='_compute_subdirectory_count',
    )
    document_scope = fields.Selection(
        [
            ('company', 'Company'),
            ('personal', 'Personal'),
        ],
        string='Document Scope',
        required=True,
        default='personal',
        index=True,
    )

    owner_user_id = fields.Many2one(
        'res.users',
        string='Document Owner',
        index=True,
        ondelete='restrict',
    )

    creation_state = fields.Selection(
        [
            ('draft', 'Draft'),
            ('created', 'Created'),
        ],
        string='Creation Status',
        default='draft',
        required=True,
        readonly=True,
        copy=False,
        index=True,
    )

    @api.depends('onedrive_item_id', 'document_scope')
    def _compute_file_count(self):
        for directory in self:

            if directory.document_scope == 'personal':
                document_folder = self.env['documents.document'].search([
                    ('type', '=', 'folder'),
                    ('onedrive_directory_id', '=', directory.id),
                ], limit=1)

                directory.file_count = (
                    self.env['documents.document'].search_count([
                        ('folder_id', '=', document_folder.id),
                        ('type', '=', 'binary'),
                    ])
                    if document_folder else 0
                )

            elif directory.onedrive_item_id:
                directory.file_count = self.env[
                    'kz.onedrive.item'
                ].search_count([
                    ('parent_item_id', '=',
                     directory.onedrive_item_id.item_id),
                    ('item_type', '=', 'file'),
                    ('active', '=', True),
                ])

            else:
                directory.file_count = 0


    @api.depends('child_ids')
    def _compute_subdirectory_count(self):
        for directory in self:
            directory.subdirectory_count = len(
                directory.child_ids.filtered('active')
            )


    def action_open_directory(self):
        self.ensure_one()

        if self.document_scope == 'personal':
            document_folder = self.env['documents.document'].search([
                ('type', '=', 'folder'),
                ('onedrive_directory_id', '=', self.id),
            ], limit=1)

            if not document_folder:
                raise UserError(
                    _("The corresponding Odoo Documents folder was not found.")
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
                    ('folder_id', '=', document_folder.id),
                ],
                'context': {
                    'default_folder_id': document_folder.id,
                    'documents_init_folder_id': document_folder.id,
                },
            }

        if not self.onedrive_item_id:
            raise UserError(
                _("This Company directory is not linked to a OneDrive folder.")
            )

        return {
            'type': 'ir.actions.act_window',
            'name': self.name,
            'res_model': 'kz.onedrive.item',
            'view_mode': 'kanban,list,form',
            'domain': [
                ('parent_item_id', '=', self.onedrive_item_id.item_id),
                ('active', '=', True),
            ],
            'context': {
                'default_config_id': self.config_id.id,
                'default_parent_item_ref': self.onedrive_item_id.id,
            },
        }

    def action_open_files(self):
        self.ensure_one()

        if self.document_scope == 'personal':
            document_folder = self.env['documents.document'].search([
                ('type', '=', 'folder'),
                ('onedrive_directory_id', '=', self.id),
            ], limit=1)

            if not document_folder:
                raise UserError(
                    _("The corresponding Odoo Documents folder was not found.")
                )

            return {
                'type': 'ir.actions.act_window',
                'name': _('%s - Files') % self.name,
                'res_model': 'documents.document',
                'view_mode': 'kanban',
                'view_id': self.env.ref(
                    'kz_onedrive_connector.view_kz_personal_document_kanban'
                ).id,
                'domain': [
                    ('folder_id', '=', document_folder.id),
                    ('type', '=', 'binary'),
                ],
                'context': {
                    'default_folder_id': document_folder.id,
                    'documents_init_folder_id': document_folder.id,
                },
            }

        if not self.onedrive_item_id:
            raise UserError(
                _("This Company directory is not linked to a OneDrive folder.")
            )

        return {
            'type': 'ir.actions.act_window',
            'name': '%s - Files' % self.name,
            'res_model': 'kz.onedrive.item',
            'view_mode': 'kanban,list,form',
            'domain': [
                ('parent_item_id', '=', self.onedrive_item_id.item_id),
                ('item_type', '=', 'file'),
                ('active', '=', True),
            ],
            'context': {
                'default_config_id': self.config_id.id,
                'default_parent_item_ref': self.onedrive_item_id.id,
                'default_item_type': 'file',
            },
        }

    def action_upload_file(self):
        self.ensure_one()

        if self.document_scope == 'personal':
            if not (
                self._is_directory_admin()
                or self.owner_user_id.id == self.env.uid
            ):
                raise AccessError(
                    _("You can upload files only into your own Personal directories.")
                )

        elif self.document_scope == 'company':
            if not (
                self._is_directory_admin()
                or self._is_config_responsible(self.config_id)
            ):
                raise AccessError(
                    _("Only the configured Responsible user or a System Administrator can upload files into Company directories.")
                )

            if not self.onedrive_item_id:
                raise UserError(
                    _("This Company directory is not linked to a OneDrive folder.")
                )

        else:
            raise UserError(_("Invalid document scope."))

        return {
            'type': 'ir.actions.act_window',
            'name': _('Upload File'),
            'res_model': 'kz.onedrive.directory.file.upload.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_directory_id': self.id,
            },
        }

    def _is_directory_admin(self):
        return (
                self.env.is_superuser()
                or self.env.user.has_group('base.group_system')
        )

    def _is_config_responsible(self, config):
        config = config.sudo().exists()

        return bool(
            config
            and self.env.user.has_group(
                'kz_onedrive_connector.group_onedrive_responsible'
            )
            and config.responsible_user_id.id == self.env.user.id
        )

    def _apply_documents_folder_access(self, document):
        """Apply scope-based access to a newly created Documents folder."""
        self.ensure_one()

        config = self.config_id
        responsible = config.responsible_user_id

        access_partners = {}

        if self.document_scope == 'company':
            # All active internal users allowed in this company get view.
            users = self.env['res.users'].sudo().search([
                ('active', '=', True),
                ('share', '=', False),
                ('company_ids', 'in', config.company_id.id),
            ])

            access_partners = {
                user.partner_id: ('view', False)
                for user in users
                if user.partner_id
            }

            # The configured Responsible user gets edit access.
            if responsible and responsible.partner_id:
                access_partners[responsible.partner_id] = (
                    'edit',
                    False,
                )

        document.action_update_access_rights(
            access_internal='none',
            access_via_link='none',
            is_access_via_link_hidden=True,
            partners=access_partners or None,
            no_propagation=True,
        )

        # Set the correct owner after applying access permissions.
        if self.document_scope == 'company':
            document.owner_id = responsible.id or False

        elif self.document_scope == 'personal':
            document.owner_id = self.owner_user_id.id


    @api.model_create_multi
    def create(self, vals_list):
        """Create the directory, Odoo Documents folder,
        and corresponding OneDrive folder.
        """

        # Validate and normalize all directory values before
        # creating any Odoo or OneDrive records.
        normalized_vals_list = []

        for original_vals in vals_list:
            vals = dict(original_vals)

            if not vals.get('config_id'):
                raise UserError(
                    _("Please select a OneDrive Configuration.")
                )

            config = self.env['kz.onedrive.config'].browse(
                vals.get('config_id')
            ).exists()

            if not config:
                raise UserError(
                    _("The selected OneDrive Configuration does not exist.")
                )

            is_admin = self._is_directory_admin()
            is_responsible = self._is_config_responsible(config)

            parent = self.browse(vals.get('parent_id')).exists()

            if vals.get('parent_id') and not parent:
                raise UserError(
                    _("The selected parent directory does not exist.")
                )

            if parent:
                if parent.config_id != config:
                    raise UserError(
                        _("The parent directory must use the same OneDrive Configuration.")
                    )

                if (
                        parent.document_scope == 'company'
                        and not parent.onedrive_item_id
                ):
                    raise UserError(
                        _("The parent Company directory is not linked to a OneDrive folder.")
                    )


                # Child directories always inherit their parent's scope and owner.
                vals['document_scope'] = parent.document_scope
                vals['owner_user_id'] = parent.owner_user_id.id or False

                if parent.document_scope == 'company':
                    if not (is_admin or is_responsible):
                        raise AccessError(
                            _("Only the configured Responsible user or a System Administrator can create directories inside a Company directory.")
                        )

                elif parent.document_scope == 'personal':
                    if not (
                            is_admin
                            or parent.owner_user_id.id == self.env.uid
                    ):
                        raise AccessError(
                            _("You cannot create directories inside another user's Personal directory.")
                        )

            else:
                scope = vals.get('document_scope', 'personal')
                owner_id = vals.get('owner_user_id') or False

                if scope not in ('company', 'personal'):
                    raise UserError(
                        _("Invalid document scope.")
                    )

                if scope == 'company':
                    if not (is_admin or is_responsible):
                        raise AccessError(
                            _("Only the configured Responsible user or a System Administrator can create Company directories.")
                        )

                    vals['owner_user_id'] = False

                else:
                    if is_admin:
                        if not owner_id:
                            raise UserError(
                                _("Please select an owner for a Personal directory.")
                            )

                    else:
                        if owner_id and owner_id != self.env.uid:
                            raise AccessError(
                                _("You can create Personal directories only for yourself.")
                            )

                        vals['owner_user_id'] = self.env.uid

                vals['document_scope'] = scope

            normalized_vals_list.append(vals)

        created_directories = self.browse()

        # Process each directory individually, preserving
        # the original creation sequence.
        for vals in normalized_vals_list:

            directory = super().create([vals])

            # Personal directories are created in Odoo only.
            # Company directories retain the existing OneDrive creation flow.
            onedrive_item = False
            parent_folder_id = False

            if directory.document_scope == 'company':

                if directory.parent_id:
                    if directory.parent_id.config_id != directory.config_id:
                        raise UserError(
                            _("The parent directory must use the same OneDrive Configuration.")
                        )

                    if not directory.parent_id.onedrive_item_id:
                        raise UserError(
                            _("The parent Company directory is not linked to a OneDrive folder.")
                        )

                    parent_folder_id = (
                        directory.parent_id.onedrive_item_id.item_id
                    )

                try:
                    if parent_folder_id:
                        result = create_folder_in_folder(
                            directory.config_id,
                            parent_folder_id,
                            directory.name,
                        )
                    else:
                        result = create_folder(
                            directory.config_id,
                            directory.name,
                        )

                except Exception as error:
                    raise UserError(
                        _("Failed to create the directory in OneDrive:\n%s")
                        % str(error)
                    )

                if not result or not result.get('id'):
                    raise UserError(
                        _("OneDrive did not return a valid folder ID.")
                    )

                onedrive_item = self.env['kz.onedrive.item'].search([
                    ('item_id', '=', result['id']),
                    ('config_id', '=', directory.config_id.id),
                ], limit=1)

                if not onedrive_item:
                    onedrive_item = (
                        self.env['kz.onedrive.item']._create_from_onedrive_sync([{
                            'name': directory.name,
                            'item_id': result['id'],
                            'item_type': 'folder',
                            'parent_item_id': parent_folder_id,
                            'web_url': result.get('webUrl'),
                            'modified_at': (
                                self.env['kz.onedrive.item']._convert_graph_datetime(
                                    result.get('lastModifiedDateTime')
                                )
                            ),
                            'config_id': directory.config_id.id,
                            'active': True,
                            'sync_status': 'synced',
                            'document_scope': directory.document_scope,
                            'owner_user_id': directory.owner_user_id.id or False,
                            'last_sync_at': fields.Datetime.now(),
                        }])
                    )

                directory.onedrive_item_id = onedrive_item.id

            # CREATE ODOO DOCUMENTS FOLDER
            Documents = self.env['documents.document']
            parent_document_folder = False

            if directory.parent_id:
                parent_document_folder = Documents.search([
                    ('type', '=', 'folder'),
                    ('name', '=', directory.parent_id.name),
                    ('onedrive_directory_id', '=', directory.parent_id.id),
                ], limit=1)
                if not parent_document_folder:
                    raise UserError(
                        _("The parent directory does not have a corresponding Odoo Documents folder.")
                    )

            document_folder_values = {
                'name': directory.name,
                'type': 'folder',
                'onedrive_directory_id': directory.id,
                'onedrive_item_id': (
                    onedrive_item.item_id if onedrive_item else False
                ),
                'onedrive_sync_status': (
                    'synced' if onedrive_item else 'pending'
                ),
                'onedrive_last_sync': (
                    fields.Datetime.now() if onedrive_item else False
                ),
            }


            if parent_document_folder:
                document_folder_values['folder_id'] = (
                    parent_document_folder.id
                )

            document_folder = Documents.create(document_folder_values)
            directory._apply_documents_folder_access(document_folder)

            # Mark the directory as created only after all creation steps succeed.
            directory.write({
                'creation_state': 'created',
            })

            created_directories |= directory

        return created_directories

    def action_view_related_files(self):
        self.ensure_one()

        # Collect this directory and all its sub-directories.
        directory_ids = []
        pending_ids = [self.id]
        visited_ids = set()

        while pending_ids:
            directory_id = pending_ids.pop()

            if directory_id in visited_ids:
                continue

            visited_ids.add(directory_id)
            directory_ids.append(directory_id)

            directory = self.browse(directory_id)
            pending_ids.extend(directory.child_ids.ids)

        directories = self.browse(directory_ids)

        if self.document_scope == 'personal':
            document_folders = self.env['documents.document'].search([
                ('type', '=', 'folder'),
                ('onedrive_directory_id', 'in', directory_ids),
            ])

            if not document_folders:
                raise UserError(
                    _("No Odoo Documents folders are linked to this directory or its sub-directories.")
                )

            return {
                'type': 'ir.actions.act_window',
                'name': _('%s - Related Files') % self.name,
                'res_model': 'documents.document',
                'view_mode': 'kanban',
                'view_id': self.env.ref(
                    'kz_onedrive_connector.view_kz_personal_document_kanban'
                ).id,
                'domain': [
                    ('folder_id', 'in', document_folders.ids),
                    ('type', '=', 'binary'),
                ],
                'context': {
                    'default_folder_id': document_folders[:1].id,
                },
            }

        # Preserve the existing Company OneDrive workflow.
        parent_item_ids = directories.mapped(
            'onedrive_item_id.item_id'
        )
        parent_item_ids = [
            item_id for item_id in parent_item_ids if item_id
        ]

        if not parent_item_ids:
            raise UserError(
                _("No OneDrive folders are linked to this directory or its sub-directories.")
            )

        return {
            'type': 'ir.actions.act_window',
            'name': '%s - Related Files' % self.name,
            'res_model': 'kz.onedrive.item',
            'view_mode': 'kanban,list,form',
            'domain': [
                ('parent_item_id', 'in', parent_item_ids),
                ('item_type', '=', 'file'),
                ('active', '=', True),
            ],
            'context': {
                'default_config_id': self.config_id.id,
            },
        }

    def action_share_directory(self):
        self.ensure_one()

        if self.document_scope == 'personal':
            if not (
                self._is_directory_admin()
                or self.owner_user_id.id == self.env.uid
            ):
                raise AccessError(
                    _("You can share only your own Personal directories.")
                )

            document_folder = self.env['documents.document'].search([
                ('type', '=', 'folder'),
                ('onedrive_directory_id', '=', self.id),
            ], limit=1)

            if not document_folder:
                raise UserError(
                    _("The corresponding Odoo Documents folder was not found.")
                )

        elif self.document_scope == 'company':
            if not self.onedrive_item_id:
                raise UserError(
                    _("This Company directory is not linked to a OneDrive folder.")
                )

        else:
            raise UserError(_("Invalid document scope."))

        return {
            'type': 'ir.actions.act_window',
            'name': _('Share Directory'),
            'res_model': 'kz.onedrive.document.share.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_directory_id': self.id,
            },
        }
