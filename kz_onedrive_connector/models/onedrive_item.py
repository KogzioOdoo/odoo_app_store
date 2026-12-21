# -*- coding: utf-8 -*-

import base64
import mimetypes
import os
from datetime import datetime
import re

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError, AccessError
from ..services.graph_service import (
    create_folder,
    create_folder_in_folder,
    create_item_preview,
    find_folder,
    find_item_in_folder,
    get_item_content,
    list_item_children,
    list_all_root_items,
    list_all_item_children,
    upload_file,
    delete_item,
)
import logging

_logger = logging.getLogger(__name__)


class OneDriveItem(models.Model):
    _name = 'kz.onedrive.item'
    _description = 'OneDrive Item'
    _order = 'item_type, name'

    name = fields.Char(
        string='Name',
        required=True,
    )

    item_id = fields.Char(
        string='OneDrive Item ID',
        index=True,
        readonly=True,
    )

    item_type = fields.Selection(
        [
            ('folder', 'Folder'),
            ('file', 'File'),
        ],
        string='Type',
        required=True,
    )

    parent_item_id = fields.Char(
        string='Parent Item ID',
        index=True,
    )
    parent_item_ref = fields.Many2one(
        'kz.onedrive.item',
        string='Parent Item',
        domain="[('item_type', '=', 'folder'), "
               "('item_id', '!=', False), "
               "('active', '=', True), "
               "('config_id', '=', config_id)]",
    )

    file_data = fields.Binary(
        string='File',
        attachment=False,
    )

    file_name = fields.Char(
        string='File Name',
    )

    is_new_item = fields.Boolean(
        compute='_compute_is_new_item',
    )

    web_url = fields.Char(
        string='OneDrive URL',
    )

    size = fields.Integer(
        string='Size',
    )

    modified_at = fields.Datetime(
        string='Last Modified',
    )

    config_id = fields.Many2one(
        'kz.onedrive.config',
        string='OneDrive Configuration',
        required=True,
        ondelete='cascade',
    )

    active = fields.Boolean(
        string='Active',
        default=True,
    )
    attachment_id = fields.Many2one(
        'ir.attachment',
        string='Attachment',
        ondelete='set null',
    )
    document_id = fields.Many2one(
        'documents.document',
        string='Odoo Document',
        ondelete='set null',
    )
    deletion_pending = fields.Boolean(
        string='Deletion Pending',
        default=False,
    )

    deletion_detected_at = fields.Datetime(
        string='Deletion Detected At',
        copy=False,
    )

    mime_type = fields.Char(string='MIME Type')

    sync_status = fields.Selection(
        [
            ('pending', 'Pending'),
            ('syncing', 'Syncing'),
            ('synced', 'Synced'),
            ('failed', 'Failed'),
        ],
        string='Sync Status',
        default='pending',
        required=True,
        readonly=True,
        index=True,
    )

    last_sync_at = fields.Datetime(
        string='Last Sync',
        copy=False,
    )

    sync_error = fields.Text(
        string='Sync Error',
        copy=False,
    )
    res_model = fields.Char(
        string='Related Model',
        index=True,
    )

    res_id = fields.Integer(
        string='Related Record ID',
        index=True,
    )
    document_scope = fields.Selection(
        [
            ('company', 'Company'),
            ('personal', 'Personal'),
        ],
        string='Document Scope',
        default='company',
        required=True,
        index=True,
    )

    owner_user_id = fields.Many2one(
        'res.users',
        string='Owner',
        index=True,
    )

    is_root_folder = fields.Boolean(
        string='Is Root Folder',
        compute='_compute_classification_access',
    )
    is_root_item = fields.Boolean(
        string='Is Root Item',
        compute='_compute_classification_access',
    )

    can_classify_scope = fields.Boolean(
        string='Can Classify Folder',
        compute='_compute_classification_access',
    )

    file_extension = fields.Selection(
        [
            ('pdf', 'PDF'),
            ('jpg', 'JPG'),
            ('jpeg', 'JPEG'),
            ('png', 'PNG'),
            ('doc', 'DOC'),
            ('docx', 'DOCX'),
            ('txt', 'TXT'),
            ('xls', 'XLS'),
            ('xlsx', 'XLSX'),
            ('csv', 'CSV'),
            ('ppt', 'PPT'),
            ('pptx', 'PPTX'),
        ],
        string='File Extension',
        required=False,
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

    def _get_safe_onedrive_folder_name(self, name):
        """Convert a business record name into a valid OneDrive folder name."""
        return re.sub(r'[\\/:*?"<>|]', '_', name or '').strip()

    @api.depends(
        'item_type',
        'parent_item_id',
        'parent_item_ref',
        'config_id',
    )
    def _compute_classification_access(self):
        for record in self:
            # Determine whether an Odoo parent folder exists.
            parent = record.parent_item_ref

            if not parent and record.parent_item_id and record.config_id:
                parent = self.env['kz.onedrive.item'].sudo().with_context(
                    active_test=False
                ).search([
                    ('item_id', '=', record.parent_item_id),
                    ('config_id', '=', record.config_id.id),
                    ('item_type', '=', 'folder'),
                ], limit=1)

            # Identify all root-level items (files and folders).
            record.is_root_item = not parent

            # Preserve the existing root-folder field.
            record.is_root_folder = (
                    record.item_type == 'folder' and not parent
            )

            is_admin = (
                    self.env.is_superuser()
                    or self.env.user.has_group('base.group_system')
            )

            responsible_user = (
                record.config_id.sudo().responsible_user_id
                if record.config_id
                else False
            )

            record.can_classify_scope = (
                    is_admin or responsible_user == self.env.user
            )

    @api.constrains('document_scope', 'owner_user_id')
    def _check_document_scope_owner(self):
        for record in self:
            if (
                    record.document_scope == 'personal'
                    and not record.owner_user_id
            ):
                raise ValidationError(
                    _("A Personal document or folder must have an owner.")
                )

            if (
                    record.document_scope == 'company'
                    and record.owner_user_id
            ):
                raise ValidationError(
                    _("A Company document or folder cannot have a personal owner.")
                )

    @api.constrains('file_data', 'file_name', 'file_extension')
    def _check_file_extension(self):
        for record in self:
            if record.item_type != 'file' or not record.file_data:
                continue

            if not record.file_extension:
                raise ValidationError(
                    _("Please select a file extension.")
                )

            actual_extension = os.path.splitext(
                record.file_name or ''
            )[1].lower().lstrip('.')

            if actual_extension != record.file_extension:
                raise ValidationError(
                    _(
                        "The uploaded file must have the selected "
                        "extension (.%(extension)s)."
                    ) % {'extension': record.file_extension}
                )

    @api.onchange('config_id', 'parent_item_ref')
    def _onchange_parent_item_ref(self):
        for record in self:
            if record.parent_item_ref:
                parent = record.parent_item_ref

                record.parent_item_id = parent.item_id

                if parent.document_scope == 'personal':
                    # Personal children inherit their parent's scope and owner.
                    record.document_scope = 'personal'
                    record.owner_user_id = parent.owner_user_id

                # For Company parents, do not overwrite the selected scope.
                # Backend validation handles permissions and invalid Personal scope.

            else:
                record.parent_item_id = False

                is_admin = (
                        self.env.is_superuser()
                        or self.env.user.has_group('base.group_system')
                )

                responsible_user = (
                    record.config_id.sudo().responsible_user_id
                    if record.config_id
                    else False
                )

                is_onedrive_responsible = (
                        self.env.user.has_group(
                            'kz_onedrive_connector.group_onedrive_responsible'
                        )
                        and responsible_user == self.env.user
                )

                if is_admin or is_onedrive_responsible:
                    record.document_scope = 'company'
                    record.owner_user_id = False
                else:
                    record.document_scope = 'personal'
                    record.owner_user_id = self.env.user

    @api.depends('item_id')
    def _compute_is_new_item(self):
        for record in self:
            record.is_new_item = not bool(record.item_id)

    def _set_sync_status(self, status, error=False):
        """Update synchronization status information."""

        self.ensure_one()

        values = {
            'sync_status': status,
            'sync_error': error or False,
        }

        if status == 'synced':
            values['last_sync_at'] = fields.Datetime.now()

        self.write(values)

    def _check_scope_change_permission(self):
        """Allow classification only to the configured OneDrive Responsible User or System Administrator."""
        for record in self:
            if self.env.is_superuser() or self.env.user.has_group(
                    'base.group_system'
            ):
                continue

            responsible_user = (
                record.config_id.sudo().responsible_user_id
            )

            is_onedrive_responsible = self.env.user.has_group(
                'kz_onedrive_connector.group_onedrive_responsible'
            )

            if (
                    not is_onedrive_responsible
                    or responsible_user != self.env.user
            ):
                raise AccessError(_(
                    "Only the configured OneDrive Responsible User "
                    "with the OneDrive Responsible group, or a "
                    "System Administrator, can change folder classification."
                ))

    def _propagate_document_scope(self):
        """Propagate root folder classification to all descendants."""
        for root in self:
            if root.item_type != 'folder':
                continue

            # Determine whether this folder has an Odoo parent.
            parent = root.parent_item_ref

            if not parent and root.parent_item_id:
                parent = self.sudo().with_context(
                    active_test=False
                ).search([
                    ('item_id', '=', root.parent_item_id),
                    ('config_id', '=', root.config_id.id),
                    ('item_type', '=', 'folder'),
                ], limit=1)

            # Only root folders initiate propagation.
            if parent:
                continue

            scope = root.document_scope
            owner_id = (
                root.owner_user_id.id
                if scope == 'personal'
                else False
            )

            pending_parent_ids = [root.item_id]
            visited_ids = set()

            while pending_parent_ids:
                parent_id = pending_parent_ids.pop(0)

                if not parent_id or parent_id in visited_ids:
                    continue

                visited_ids.add(parent_id)

                children = self.sudo().with_context(
                    active_test=False
                ).search([
                    ('config_id', '=', root.config_id.id),
                    ('parent_item_id', '=', parent_id),
                ])

                if not children:
                    continue

                children.sudo().write({
                    'document_scope': scope,
                    'owner_user_id': owner_id,
                })

                pending_parent_ids.extend(
                    children.filtered(
                        lambda item: item.item_type == 'folder'
                    ).mapped('item_id')
                )

    @api.model_create_multi
    def create(self, vals_list):
        """Apply classification rules when creating OneDrive items."""
        return self._create_items(vals_list, trusted_sync=False)

    @api.model_create_multi
    def _create_from_onedrive_sync(self, vals_list):
        """Create items through trusted internal synchronization workflows."""
        return self._create_items(vals_list, trusted_sync=True)


    def _create_items(self, vals_list, trusted_sync=False):
        """Prepare item values and enforce manual creation permissions."""
        prepared_values = []

        for incoming_values in vals_list:
            values = dict(incoming_values)
            config_id = values.get('config_id')
            parent_item_id = values.get('parent_item_id')
            parent = False

            # Resolve the parent using the Odoo relationship first.
            parent_ref_id = values.get('parent_item_ref')
            if parent_ref_id:
                parent = self.sudo().browse(parent_ref_id).exists()

                if parent:
                    if parent.item_type != 'folder':
                        raise ValidationError(_(
                            "The parent item must be a folder."
                        ))
                    if parent.config_id.id != config_id:
                        raise ValidationError(_(
                            "The parent folder must belong to the same "
                            "OneDrive configuration."
                        ))

            # Fall back to the Graph parent ID for existing sync flows.
            if not parent and parent_item_id and config_id:
                parent = self.sudo().with_context(
                    active_test=False
                ).search([
                    ('item_id', '=', parent_item_id),
                    ('config_id', '=', config_id),
                    ('item_type', '=', 'folder'),
                ], limit=1)


            if parent:
                # Enforce permissions for manual nested-item creation.
                if not trusted_sync:
                    is_admin = (
                        self.env.is_superuser()
                        or self.env.user.has_group('base.group_system')
                    )

                    is_onedrive_responsible = (
                        self.env.user.has_group(
                            'kz_onedrive_connector.group_onedrive_responsible'
                        )
                        and parent.config_id.sudo().responsible_user_id.id
                        == self.env.user.id
                    )

                    if parent.document_scope == 'company':

                        # Ordinary users cannot create items inside Company folders.
                        if not (is_admin or is_onedrive_responsible):
                            raise AccessError(_(
                                "You are not permitted to create documents "
                                "inside a Company-scope directory."
                            ))

                        # Responsible users and administrators cannot create
                        # Personal items inside Company folders.
                        requested_scope = values.get(
                            'document_scope',
                            parent.document_scope,
                        )

                        if requested_scope == 'personal':
                            raise ValidationError(_(
                                "Cannot create a Personal-scope document "
                                "inside a Company-scope root folder."
                            ))

                    if (
                        parent.document_scope == 'personal'
                        and parent.owner_user_id.id != self.env.user.id
                        and not is_admin
                    ):
                        raise AccessError(_(
                            "You can create items only inside your own "
                            "Personal folders."
                        ))

                # Preserve existing parent classification inheritance.
                values['parent_item_ref'] = parent.id
                values['document_scope'] = parent.document_scope
                values['owner_user_id'] = (
                    parent.owner_user_id.id
                    if parent.document_scope == 'personal'
                    else False
                )


            elif not trusted_sync:
                # Manual root-item creation permissions.
                config = self.env[
                    'kz.onedrive.config'
                ].sudo().browse(config_id).exists()

                is_admin = (
                    self.env.is_superuser()
                    or self.env.user.has_group('base.group_system')
                )

                is_onedrive_responsible = (
                    self.env.user.has_group(
                        'kz_onedrive_connector.group_onedrive_responsible'
                    )
                    and config
                    and config.responsible_user_id.id == self.env.user.id
                )

                # Normal employees can create only their own Personal items.
                if not is_admin and not is_onedrive_responsible:
                    requested_owner = values.get('owner_user_id')

                    if (
                        requested_owner
                        and requested_owner != self.env.user.id
                    ):
                        raise AccessError(_(
                            "You can create Personal items only for yourself."
                        ))

                    # Always enforce Personal scope for ordinary employees.
                    values['document_scope'] = 'personal'
                    values['owner_user_id'] = self.env.user.id

                else:
                    # Company items must not retain a Personal owner.
                    if values.get('document_scope') == 'company':
                        values['owner_user_id'] = False

                    # OneDrive Responsible users can create Personal
                    # items only for themselves.
                    elif (
                        values.get('document_scope') == 'personal'
                        and is_onedrive_responsible
                        and not is_admin
                    ):
                        requested_owner = values.get('owner_user_id')

                        if (
                            requested_owner
                            and requested_owner != self.env.user.id
                        ):
                            raise AccessError(_(
                                "You can create Personal items only for yourself."
                            ))

                        values['owner_user_id'] = self.env.user.id

                    # Administrators must specify an owner for Personal items.
                    elif values.get('document_scope') == 'personal':
                        if not values.get('owner_user_id'):
                            raise ValidationError(_(
                                "Please select an owner for Personal items."
                            ))

                # Preserve root-item classification validation.
                if (
                    'document_scope' in values
                    or 'owner_user_id' in values
                ):
                    if values.get('item_type') not in ('file', 'folder'):
                        raise AccessError(_(
                            "Only root-level files and folders can be "
                            "manually classified."
                        ))

            prepared_values.append(values)

        return super(OneDriveItem, self).create(prepared_values)

    def write(self, vals):
        """Protect classification changes and enforce parent inheritance."""
        scope_fields = {'document_scope', 'owner_user_id'}
        changing_scope = bool(scope_fields.intersection(vals))

        write_vals = vals.copy()

        if changing_scope:
            # Automatically clear the owner when changing to Company.
            if write_vals.get('document_scope') == 'company':
                write_vals['owner_user_id'] = False

            if changing_scope:
                for record in self:
                    parent = record.parent_item_ref

                    # Resolve older records that have no parent reference.
                    if not parent and record.parent_item_id:
                        parent = self.sudo().with_context(
                            active_test=False
                        ).search([
                            ('item_id', '=', record.parent_item_id),
                            ('config_id', '=', record.config_id.id),
                            ('item_type', '=', 'folder'),
                        ], limit=1)

                    if parent:
                        expected_scope = parent.document_scope
                        expected_owner = (
                            parent.owner_user_id.id
                            if expected_scope == 'personal'
                            else False
                        )

                        if (
                                write_vals.get('document_scope', expected_scope)
                                != expected_scope
                                or write_vals.get('owner_user_id', expected_owner)
                                != expected_owner
                        ):
                            raise AccessError(_(
                                "Nested items must inherit their classification "
                                "and owner from their parent folder."
                            ))

                        continue

                    # No Odoo parent folder: this is a root-level item.
                    if record.item_type not in ('file', 'folder'):
                        raise AccessError(_(
                            "Only root-level files and folders can be manually classified."
                        ))

                    record._check_scope_change_permission()

        result = super().write(write_vals)

        if changing_scope:
            self._propagate_document_scope()

        return result

    def action_open_in_onedrive(self):
        """Open the item in Microsoft OneDrive."""
        self.ensure_one()
        self.check_access('read')

        return {
            'type': 'ir.actions.act_url',
            'url': self.web_url,
            'target': 'new',
        }

    def action_share_item(self):
        """Open the Share wizard for this OneDrive item."""
        self.ensure_one()
        self.check_access('read')

        if not self.web_url:
            raise UserError(
                _("This OneDrive item does not have a sharing URL.")
            )

        return {
            'type': 'ir.actions.act_window',
            'name': _('Share OneDrive Item'),
            'res_model': 'kz.onedrive.document.share.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_onedrive_item_id': self.id,
            },
        }

    def action_create_in_onedrive(self):
        """Create this new item directly in OneDrive."""

        self.ensure_one()

        if self.item_id:
            raise UserError(
                _("This item already exists in OneDrive.")
            )

        if not self.name:
            raise UserError(
                _("Please enter a name for the item.")
            )

        if not self.config_id:
            raise UserError(
                _("Please select a OneDrive configuration.")
            )

        config = self.config_id

        # ---------------------------------------------------------
        # DETERMINE PARENT
        # ---------------------------------------------------------

        parent_id = False

        if self.parent_item_ref:

            if self.parent_item_ref.item_type != 'folder':
                raise UserError(
                    _("The parent item must be a folder.")
                )

            parent_id = self.parent_item_ref.item_id

            if not parent_id:
                raise UserError(
                    _("The selected parent folder does not exist in OneDrive.")
                )

        try:

            # -----------------------------------------------------
            # CREATE FOLDER
            # -----------------------------------------------------

            if self.item_type == 'folder':

                if parent_id:
                    graph_item = create_folder_in_folder(
                        config,
                        parent_id,
                        self.name,
                    )
                else:
                    graph_item = create_folder(
                        config,
                        self.name,
                    )

            # -----------------------------------------------------
            # CREATE FILE
            # -----------------------------------------------------

            elif self.item_type == 'file':

                if not self.file_data:
                    raise UserError(_("Please select a file to upload."))

                if not self.file_extension:
                    raise UserError(_("Please select a file extension."))

                # Original uploaded filename, used only for validation

                uploaded_file_name = self.file_name or ''

                actual_extension = os.path.splitext(uploaded_file_name)[1].lower().lstrip('.')

                if actual_extension != self.file_extension:
                    raise UserError(

                        _("The uploaded file must have the selected extension (.%(extension)s).")

                        % {'extension': self.file_extension}

                    )

                # Use the name entered in the Odoo Name field

                file_name = self.name.strip()

                # Add the selected extension if it is not already present

                if not file_name.lower().endswith('.' + self.file_extension):
                    file_name = f"{file_name}.{self.file_extension}"

                file_content = base64.b64decode(self.file_data)

                graph_item = upload_file(

                    config,

                    parent_id,

                    file_name,

                    file_content,

                )

            else:
                raise UserError(
                    _("Please select either File or Folder.")
                )
            if not graph_item or not graph_item.get('id'):
                raise UserError(
                    _("OneDrive did not return a valid item ID.")
                )


        except UserError:

            raise


        except Exception as error:

            self.write({

                'sync_status': 'failed',

                'sync_error': str(error),

                'last_sync_at': fields.Datetime.now(),

            })

            raise UserError(

                _("Could not create the item in OneDrive:\n\n%s")

                % str(error)

            )

        # ---------------------------------------------------------
        # STORE GRAPH INFORMATION
        # ---------------------------------------------------------

        self.write({
            'name': graph_item.get('name') or self.name,
            'item_id': graph_item.get('id'),
            'parent_item_id': (
                    graph_item.get('parentReference', {}).get('id')
                    or parent_id
            ),
            'web_url': graph_item.get('webUrl'),
            'size': graph_item.get('size', 0),
            'mime_type': (
                graph_item.get('file', {}).get('mimeType')
                if graph_item.get('file')
                else False
            ),
            'sync_status': 'synced',
            'sync_error': False,
            'last_sync_at': fields.Datetime.now(),
            'active': True,
        })

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('OneDrive'),
                'message': _(
                    '%s created successfully in OneDrive.'
                ) % self.name,
                'type': 'success',
                'sticky': False,
                'next': {
                    'type': 'ir.actions.client',
                    'tag': 'reload',
                },
            },
        }

    def _convert_graph_datetime(self, value):
        """Convert Microsoft Graph datetime to Odoo datetime format."""

        if not value:
            return False

        return datetime.fromisoformat(
            value.replace('Z', '+00:00')
        ).replace(tzinfo=None)

    def _get_graph_item_type(self, item):
        """Return the supported OneDrive item type."""

        remote_item = item.get('remoteItem', {})
        remote_parent = remote_item.get('parentReference', {})

        # Ignore Personal Vault / inaccessible remote folders.
        if (
                remote_item
                and remote_item.get('folder')
                and remote_parent.get('driveType') == 'personal'
        ):
            return False

        if item.get('folder') or remote_item.get('folder'):
            return 'folder'

        if item.get('file') or remote_item.get('file'):
            return 'file'

        return False



    def _sync_document_folder(self):
        """Create or find the corresponding Odoo Documents folder."""
        self.ensure_one()

        if self.item_type != 'folder':
            return False

        Documents = self.env['documents.document']
        Mapping = self.env['kz.onedrive.mapping']

        # Preserve existing mapped-directory behavior.
        mapping = Mapping.search([
            ('config_id', '=', self.config_id.id),
            ('onedrive_folder_id', '=', self.item_id),
            ('active', '=', True),
        ], limit=1)

        if mapping and mapping.document_directory_id:
            document_folder = mapping.document_directory_id
            self.document_id = document_folder.id
            return document_folder

        # Resolve the exact parent OneDrive folder.
        parent_document = False

        if self.parent_item_id:
            parent_item = self.sudo().with_context(
                active_test=False
            ).search([
                ('item_id', '=', self.parent_item_id),
                ('config_id', '=', self.config_id.id),
                ('item_type', '=', 'folder'),
            ], limit=1)

            if not parent_item:
                raise UserError(_(
                    "The parent OneDrive folder could not be found. "
                    "Please synchronize the parent folder first."
                ))

            if not parent_item.document_id:
                raise UserError(_(
                    "The parent OneDrive folder '%s' does not yet "
                    "have a corresponding Odoo Documents folder. "
                    "Please synchronize the parent folder first."
                ) % parent_item.name)

            parent_document = parent_item.document_id

        # First search for the exact OneDrive item relationship.
        document_folder = Documents.search([
            ('onedrive_item_id', '=', self.item_id),
            ('type', '=', 'folder'),
        ], limit=1)

        if document_folder:
            # Correct the parent relationship without creating
            # another Documents folder.
            if document_folder.folder_id != parent_document:
                document_folder.write({
                    'folder_id': (
                        parent_document.id if parent_document else False
                    ),
                })

        else:
            # Reuse only an unlinked legacy folder with the same
            # name and parent. Do not take another OneDrive item's
            # Documents folder.
            document_folder = Documents.search([
                ('name', '=', self.name),
                ('type', '=', 'folder'),
                (
                    'folder_id',
                    '=',
                    parent_document.id if parent_document else False,
                ),
                ('onedrive_item_id', '=', False),
            ], limit=1)

            if not document_folder:
                document_folder = Documents.create({
                    'name': self.name,
                    'type': 'folder',
                    'folder_id': (
                        parent_document.id if parent_document else False
                    ),
                })

        # Link the OneDrive item and mapping to the Documents folder.
        self.document_id = document_folder.id

        document_folder.write({
            'onedrive_item_id': self.item_id,
            'onedrive_mapping_id': mapping.id if mapping else False,
        })

        return document_folder

    def _get_onedrive_item_path(self):
        """Return the full OneDrive path of this item."""
        self.ensure_one()

        path_parts = [self.name]
        current_item = self

        while current_item.parent_item_id:
            parent_item = self.with_context(
                active_test=False
            ).search([
                ('item_id', '=', current_item.parent_item_id),
                ('config_id', '=', current_item.config_id.id),
            ], limit=1)

            if not parent_item:
                break

            path_parts.insert(0, parent_item.name)
            current_item = parent_item

        return ' / '.join(path_parts)


    def _refresh_process_graph_items(
        self,
        config,
        items,
        parent_item_id=False,
        permissions=None,
    ):
        """Process Graph items safely for the user-facing Refresh action."""

        permissions = permissions or self._get_refresh_permissions(config)
        # Keep every Graph item ID, including unsupported item types,
        # so they are not incorrectly treated as deleted.
        remote_item_ids = {
            graph_item.get('id')
            for graph_item in items
            if graph_item.get('id')
        }

        # Detect missing local items in this folder.
        self._refresh_detect_deleted_items(
            config,
            parent_item_id,
            remote_item_ids,
            permissions,
        )

        parent_folder = False

        # Resolve the parent internally, including inactive records.
        if parent_item_id:
            parent_folder = self.sudo().with_context(
                active_test=False
            ).search([
                ('item_id', '=', parent_item_id),
                ('config_id', '=', config.id),
                ('item_type', '=', 'folder'),
            ], limit=1)

            if not parent_folder:
                return

            # Do not process another user's Personal folder.
            if not self._can_refresh_existing_item(
                parent_folder, permissions
            ):
                return

        for graph_item in items:
            item_id = graph_item.get('id')

            if not item_id:
                continue

            item_type = self._get_graph_item_type(graph_item)

            if not item_type:
                continue

            # Find existing records without record-rule filtering.
            existing_item = self.sudo().with_context(
                active_test=False
            ).search([
                ('item_id', '=', item_id),
                ('config_id', '=', config.id),
            ], limit=1)

            if existing_item:
                # Do not expose or update another user's Personal item.
                if not self._can_refresh_existing_item(
                    existing_item, permissions
                ):
                    continue

                # Never modify existing classification or ownership.
                values = {
                    'name': graph_item.get('name', 'Unnamed'),
                    'item_type': item_type,
                    'parent_item_id': parent_item_id,
                    'parent_item_ref': (
                        parent_folder.id if parent_folder else False
                    ),
                    'web_url': graph_item.get('webUrl'),
                    'size': graph_item.get('size', 0),
                    'modified_at': self._convert_graph_datetime(
                        graph_item.get('lastModifiedDateTime')
                    ),
                    'mime_type': graph_item.get('file', {}).get(
                        'mimeType'
                    ),
                    'active': True,
                    'deletion_pending': False,
                    'deletion_detected_at': False,
                }

                content_changed = (
                    existing_item.modified_at != values['modified_at']
                )

                current_item = self.browse(existing_item.id)
                current_item.write(values)
            else:
                # New root discovery is restricted to Responsible/Admin.
                if not parent_item_id:
                    if not permissions['can_discover_root_items']:
                        continue

                    document_scope = 'company'
                    owner_user_id = False

                else:
                    # Nested records inherit their parent's classification.
                    document_scope = parent_folder.document_scope
                    owner_user_id = (
                        parent_folder.owner_user_id.id
                        if document_scope == 'personal'
                        else False
                    )

                values = {
                    'name': graph_item.get('name', 'Unnamed'),
                    'item_id': item_id,
                    'item_type': item_type,
                    'parent_item_id': parent_item_id,
                    'parent_item_ref': (
                        parent_folder.id if parent_folder else False
                    ),
                    'web_url': graph_item.get('webUrl'),
                    'size': graph_item.get('size', 0),
                    'modified_at': self._convert_graph_datetime(
                        graph_item.get('lastModifiedDateTime')
                    ),
                    'mime_type': graph_item.get('file', {}).get(
                        'mimeType'
                    ),
                    'config_id': config.id,
                    'document_scope': document_scope,
                    'owner_user_id': owner_user_id,
                    'sync_status': 'pending',
                }

                current_item = self._create_from_onedrive_sync(
                    [values]
                )

                content_changed = True

            # Synchronize folders immediately.
            # Defer file-content downloads to the background worker.
            try:
                if item_type == 'folder':
                    current_item._set_sync_status('syncing')
                    current_item._sync_document_folder()
                    current_item._set_sync_status('synced')

                elif item_type == 'file':
                    if (
                            content_changed
                            or not current_item.attachment_id
                            or not current_item.document_id
                    ):
                        current_item._set_sync_status('pending')
                    else:
                        current_item._set_sync_status('synced')

            except Exception as error:
                current_item._set_sync_status(
                    'failed',
                    str(error),
                )

            # Recursively refresh all pages of nested folders.
            # Continue OneDrive discovery even if the parent folder
            # cannot yet be represented in Odoo Documents.
            if item_type == 'folder':
                children = list_all_item_children(
                    config,
                    item_id,
                )

                if children:
                    self._refresh_process_graph_items(
                        config,
                        children,
                        parent_item_id=item_id,
                        permissions=permissions,
                    )

    def _sync_graph_items(self, config, items, parent_item_id=False, sync_content=True):
        """Create or update Odoo records from Microsoft Graph items."""

        supported_items = []

        for item in items:

            item_id = item.get('id')

            if not item_id:
                continue

            item_type = self._get_graph_item_type(item)

            if item_type:
                supported_items.append((item, item_type))
            else:
                _logger.warning(
                    "DEBUG BEFORE SEARCH: cursor=%s closed=%s",
                    self.env.cr,
                    getattr(self.env.cr, "closed", "N/A"),
                )
                existing_item = self.with_context(
                    active_test=False
                ).search([
                    ('item_id', '=', item_id),
                    ('config_id', '=', config.id),
                ], limit=1)

                if existing_item:
                    existing_item.active = False
        # Inherit document scope and ownership from the parent folder.
        parent_folder = False

        if parent_item_id:
            parent_folder = self.with_context(
                active_test=False
            ).search([
                ('item_id', '=', parent_item_id),
                ('config_id', '=', config.id),
                ('item_type', '=', 'folder'),
            ], limit=1)

        remote_item_ids = {
            item['id']
            for item, _ in supported_items
        }

        local_items = self.search([
            ('config_id', '=', config.id),
            ('parent_item_id', '=', parent_item_id),
        ])

        for local_item in local_items:
            if local_item.item_id not in remote_item_ids:
                local_item.write({
                    'deletion_pending': True,
                    'deletion_detected_at': fields.Datetime.now(),
                })
        for item, item_type in supported_items:

            existing_item = self.with_context(
                active_test=False
            ).search([
                ('item_id', '=', item['id']),
                ('config_id', '=', config.id),
            ], limit=1)

            values = {
                'name': item.get('name', 'Unnamed'),
                'item_id': item['id'],
                'item_type': item_type,
                'parent_item_id': parent_item_id,
                'parent_item_ref': parent_folder.id if parent_folder else False,
                'web_url': item.get('webUrl'),
                'size': item.get('size', 0),
                'modified_at': self._convert_graph_datetime(
                    item.get('lastModifiedDateTime')
                ),
                'mime_type': item.get('file', {}).get('mimeType'),
                'config_id': config.id,
                'active': True,
                'deletion_pending': False,
                'deletion_detected_at': False,
            }
            # Preserve the parent's document scope and ownership.
            if parent_folder:
                values.update({
                    'document_scope': parent_folder.document_scope,
                    'owner_user_id': (
                        parent_folder.owner_user_id.id
                        if parent_folder.document_scope == 'personal'
                           and parent_folder.owner_user_id
                        else False
                    ),
                })

            if existing_item:
                content_changed = (
                        existing_item.modified_at != values['modified_at']
                )
                existing_item.write(values)
                current_item = existing_item
            else:
                values['sync_status'] = 'pending'
                current_item = self._create_from_onedrive_sync([values])
                content_changed = True


            try:

                if item_type == 'folder':
                    current_item._set_sync_status('syncing')
                    current_item._sync_document_folder()
                    current_item._set_sync_status('synced')

                elif item_type == 'file':

                    if sync_content:
                        current_item._set_sync_status('syncing')

                        if content_changed or not current_item.attachment_id:
                            response = get_item_content(
                                config,
                                current_item.item_id,
                            )
                            current_item._sync_file_attachment(response)

                        current_item._set_sync_status('synced')

                    elif content_changed or not current_item.attachment_id:
                        current_item._set_sync_status('pending')

            except Exception as error:
                current_item._set_sync_status(
                    'failed',
                    str(error),
                )


    def _sync_graph_tree(self, config, items, parent_item_id=False, sync_content=True):
        """Synchronize OneDrive items recursively, including nested folders."""

        self._sync_graph_items(
            config,
            items,
            parent_item_id,
            sync_content=sync_content,
        )

        for item in items:
            item_id = item.get('id')

            if not item_id:
                continue

            item_type = self._get_graph_item_type(item)

            if item_type != 'folder':
                continue

            # Continue into descendants only when the parent folder
            # has a successfully synchronized Odoo Documents folder.
            parent_record = self.sudo().with_context(
                active_test=False
            ).search([
                ('item_id', '=', item_id),
                ('config_id', '=', config.id),
                ('item_type', '=', 'folder'),
            ], limit=1)

            if (
                    not parent_record
                    or not parent_record.document_id
                    or parent_record.sync_status != 'synced'
            ):
                _logger.warning(
                    "Skipping descendants of OneDrive folder %s: "
                    "its Odoo Documents folder is not synchronized.",
                    item_id,
                )
                continue

            children = list_all_item_children(
                config,
                item_id,
            )

            if children:
                _logger.warning(
                    "DEBUG BEFORE SEARCH: cursor=%s closed=%s",
                    self.env.cr,
                    getattr(self.env.cr, "closed", "N/A"),
                )
                self._sync_graph_tree(
                    config,
                    children,
                    item_id,
                    sync_content=sync_content,
                )

    @api.model
    def _get_refresh_permissions(self, config):
        """Identify the current user's OneDrive refresh permissions."""

        user = self.env.user

        is_admin = (
            self.env.is_superuser()
            or user.has_group('base.group_system')
        )

        is_responsible = (
            user.has_group(
                'kz_onedrive_connector.group_onedrive_responsible'
            )
            and config.sudo().responsible_user_id.id == user.id
        )

        return {
            'is_admin': is_admin,
            'is_responsible': is_responsible,
            'can_discover_root_items': is_admin or is_responsible,
        }

    @api.model
    def _can_refresh_existing_item(
        self, item, permissions
    ):
        """Check whether the current user can refresh an existing item."""

        if permissions['is_admin']:
            return True

        if item.document_scope == 'company':
            return True

        if (
            item.document_scope == 'personal'
            and item.owner_user_id.id == self.env.user.id
        ):
            return True

        return False

    @api.model
    def _can_detect_refresh_deletion(self, item, permissions):
        """Check who can receive an external deletion confirmation."""

        if permissions['is_admin']:
            return True

        if item.document_scope == 'personal':
            return item.owner_user_id.id == self.env.user.id

        if item.document_scope == 'company':
            return permissions['is_responsible']

        return False

    @api.model
    def _refresh_detect_deleted_items(
        self,
        config,
        parent_item_id,
        remote_item_ids,
        permissions,
    ):
        """Detect externally deleted items without affecting unauthorized records."""

        local_items = self.sudo().with_context(
            active_test=False
        ).search([
            ('config_id', '=', config.id),
            ('parent_item_id', '=', parent_item_id or False),
            ('active', '=', True),
        ])

        for item in local_items:
            if item.item_id in remote_item_ids:
                continue

            if not self._can_detect_refresh_deletion(
                item, permissions
            ):
                continue

            # Preserve the original detection timestamp.
            if not item.deletion_pending:
                item.sudo().write({
                    'deletion_pending': True,
                    'deletion_detected_at': fields.Datetime.now(),
                })




    def action_refresh_onedrive_items(self):
        """Refresh OneDrive items according to the current user's permissions."""

        # Find the active configuration for the selected company.
        config = self.env['kz.onedrive.config'].search([
            ('company_id', '=', self.env.company.id),
            ('active', '=', True),
        ], limit=1)

        if not config:
            raise UserError(_(
                "No active OneDrive configuration was found "
                "for the currently selected company."
            ))

        if config.connection_status != 'connected':
            raise UserError(_(
                "The OneDrive configuration for the currently "
                "selected company is not connected."
            ))

        # Identify the current user's refresh permissions.
        permissions = self._get_refresh_permissions(config)

        # Retrieve every root item, including subsequent Graph pages.
        root_items = list_all_root_items(config)

        # Process existing accessible items and permitted root discovery.
        self._refresh_process_graph_items(
            config,
            root_items,
            permissions=permissions,
        )

        # Find pending deletions using an internal search.
        # Filter them according to the current user's authorization.
        pending_items = self.sudo().with_context(
            active_test=False
        ).search([
            ('config_id', '=', config.id),
            ('deletion_pending', '=', True),
            ('active', '=', True),
        ], order='deletion_detected_at, id')

        pending_item = pending_items.filtered(
            lambda item: self._can_detect_refresh_deletion(
                item, permissions
            )
        )[:1]

        # Open the existing confirmation wizard for the first
        # deletion the current user is authorized to handle.
        if pending_item:
            wizard = self.env[
                'kz.onedrive.deletion.wizard'
            ].create({
                'item_id': pending_item.id,
                'refresh_sequence': True,
            })

            return {
                'type': 'ir.actions.act_window',
                'name': _('OneDrive Item Deleted'),
                'res_model': 'kz.onedrive.deletion.wizard',
                'res_id': wizard.id,
                'view_mode': 'form',
                'target': 'new',
            }

        # No eligible deletion confirmation: return to OneDrive Items.
        return self.env.ref(
            'kz_onedrive_connector.action_kz_onedrive_items'
        ).sudo().read()[0]


    def _sync_file_attachment(self, response):
        """Create or update the Odoo attachment and Documents record."""
        self.ensure_one()

        Documents = self.env['documents.document']
        Attachment = self.env['ir.attachment']

        # Find the mapping for this OneDrive configuration.
        # The existing Documents record is matched using its exact
        # OneDrive item ID and mapping configuration.
        mapping = self.env['kz.onedrive.mapping'].search([
            ('config_id', '=', self.config_id.id),
            ('active', '=', True),
        ])

        mapping_ids = mapping.ids

        document = False

        if mapping_ids:
            document = Documents.search([
                ('onedrive_item_id', '=', self.item_id),
                ('onedrive_mapping_id', 'in', mapping_ids),
            ], limit=1)

        # Fall back to the existing relationship only when it
        # refers to this exact OneDrive item.
        if not document and self.document_id:
            if self.document_id.onedrive_item_id == self.item_id:
                document = self.document_id

        # Find and validate the corresponding Odoo Documents parent.
        parent_document = False

        if self.parent_item_id:
            parent_item = self.with_context(
                active_test=False
            ).search([
                ('item_id', '=', self.parent_item_id),
                ('config_id', '=', self.config_id.id),
                ('item_type', '=', 'folder'),
            ], limit=1)

            if not parent_item:
                raise UserError(_(
                    "The parent OneDrive folder could not be found. "
                    "Please synchronize the parent folder first."
                ))

            if not parent_item.document_id:
                raise UserError(_(
                    "The parent OneDrive folder '%s' does not yet "
                    "have a corresponding Odoo Documents folder. "
                    "Please synchronize the parent folder first."
                ) % parent_item.name)

            parent_document = parent_item.document_id

        # Reuse the attachment belonging to the existing document.
        if document and document.attachment_id:
            attachment = document.attachment_id

            # Update file content and metadata only.
            # Preserve the existing attachment resource ownership.
            attachment.write({
                'name': self.name,
                'datas': base64.b64encode(response.content),
                'mimetype': self.mime_type or 'application/octet-stream',
            })

        elif self.attachment_id:
            attachment = self.attachment_id

            attachment.write({
                'name': self.name,
                'datas': base64.b64encode(response.content),
                'mimetype': self.mime_type or 'application/octet-stream',
            })

        else:
            # Create a new attachment only when no reusable
            # attachment exists.
            attachment = Attachment.create({
                'name': self.name,
                'res_model': self._name,
                'res_id': self.id,
                'datas': base64.b64encode(response.content),
                'mimetype': self.mime_type or 'application/octet-stream',
            })

        self.attachment_id = attachment.id

        # If no document was found by OneDrive item ID,
        # check whether this attachment already has a Documents record.
        if not document:
            document = Documents.search([
                ('attachment_id', '=', attachment.id),
            ], limit=1)

        document_values = {
            'name': self.name,
            'attachment_id': attachment.id,
            'onedrive_item_id': self.item_id,
        }

        if mapping and (
                not document or not document.onedrive_mapping_id
        ):
            document_values['onedrive_mapping_id'] = mapping[0].id

        if parent_document:
            document_values['folder_id'] = parent_document.id
        elif not document:
            document_values['folder_id'] = False

        # Update the existing record or create a new one.
        if document:
            document.write(document_values)
        else:
            document = Documents.create(document_values)

        # Keep the OneDrive item linked to the correct Documents record.
        self.document_id = document.id

    def _guess_mime_type(self):
        """Return the best available MIME type for this file."""
        self.ensure_one()
        mime = self.mime_type or (
            self.attachment_id.mimetype if self.attachment_id else False
        )
        if mime and mime != 'application/octet-stream':
            return mime

        guessed, _encoding = mimetypes.guess_type(self.name or '')
        return guessed or mime or 'application/octet-stream'

    def _get_preview_kind(self, mime_type):
        """Map MIME type / filename to a frontend preview mode."""
        self.ensure_one()
        name = (self.name or '').lower()
        mime = (mime_type or '').lower()

        if mime.startswith('image/') or name.endswith((
                '.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.svg',
        )):
            return 'image'
        if mime == 'application/pdf' or name.endswith('.pdf'):
            return 'pdf'
        if mime.startswith('audio/') or name.endswith((
                '.mp3', '.wav', '.ogg', '.m4a', '.aac', '.flac',
        )):
            return 'audio'
        if mime.startswith('video/') or name.endswith((
                '.mp4', '.webm', '.ogg', '.mov', '.mkv',
        )):
            return 'video'
        if (
                mime in ('text/csv', 'application/csv', 'text/comma-separated-values')
                or name.endswith('.csv')
        ):
            return 'csv'
        if mime.startswith('text/') or name.endswith((
                '.txt', '.log', '.md', '.json', '.xml', '.sql', '.py', '.js', '.css',
        )):
            return 'text'
        if mime in (
                'application/msword',
                'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                'application/vnd.ms-excel',
                'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                'application/vnd.ms-powerpoint',
                'application/vnd.openxmlformats-officedocument.presentationml.presentation',
                'application/rtf',
        ) or name.endswith((
                '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx', '.rtf',
        )):
            return 'office'
        return 'unsupported'

    def _get_office_preview_url(self):
        """Ask Microsoft Graph for an embeddable Office preview URL."""
        self.ensure_one()
        try:
            preview = create_item_preview(self.config_id, self.item_id)
        except UserError:
            return False
        url = preview.get('getUrl') or False
        if url and 'nb=' not in url:
            url = f'{url}{"&" if "?" in url else "?"}nb=true'
        return url

    def action_view_file(self):
        """Open the synchronized file in the preview wizard."""
        self.ensure_one()

        if not self.attachment_id:
            raise UserError(
                "This file is not synchronized yet. Please sync it first."
            )

        mime_type = self._guess_mime_type()
        preview_kind = self._get_preview_kind(mime_type)

        # Keep attachment Content-Type correct so <audio>/<video> work.
        if (
                self.attachment_id
                and mime_type
                and self.attachment_id.mimetype != mime_type
        ):
            self.attachment_id.sudo().write({'mimetype': mime_type})

        office_preview_url = False
        if preview_kind == 'office':
            office_preview_url = self._get_office_preview_url()

        wizard = self.env['kz.onedrive.file.preview.wizard'].create({
            'file_url': f'/web/content/{self.attachment_id.id}?download=false',
            'mime_type': mime_type,
            'file_name': self.name,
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

    def action_download_file(self):
        """Download the synchronized file attachment."""
        self.ensure_one()
        self.check_access('read')

        return {
            'type': 'ir.actions.act_url',
            'url': f'/web/content/{self.attachment_id.id}?download=true',
            'target': 'self',
        }

    def action_open_folder(self):
        """Open the selected OneDrive folder in Odoo."""
        self.ensure_one()

        self.check_access('read')

        if self.item_type != 'folder':
            return False

        children_data = list_item_children(
            self.config_id,
            self.item_id,
        )

        children = children_data.get('value', [])

        self._sync_graph_items(
            self.config_id,
            children,
            self.item_id,
        )

        return {
            'type': 'ir.actions.act_window',
            'name': self.name,
            'res_model': 'kz.onedrive.item',
            'view_mode': 'kanban,list,form',
            'target': 'current',
            'domain': [
                ('parent_item_id', '=', self.item_id),
                ('config_id', '=', self.config_id.id),
            ],
        }

    def _get_related_record(self):
        """Return the Odoo business record linked to this OneDrive item."""
        self.ensure_one()

        if not self.res_model or not self.res_id:
            return False

        return self.env[self.res_model].browse(self.res_id).exists()

    @api.model
    def _get_business_record_items(self, res_model, res_id):
        """Return OneDrive items linked to an Odoo business record."""
        return self.search([
            ("res_model", "=", res_model),
            ("res_id", "=", res_id),
        ])

    # ---------------------------------------------------------
    # CHATTER - GET BUSINESS RECORD ITEMS
    # ---------------------------------------------------------

    @api.model
    def get_chatter_items(self, res_model, res_id):

        if not res_model or not res_id:
            return {
                'record_name': '',
                'record_folder_id': False,
                'items': [],
            }

        record = self.env[res_model].browse(int(res_id))

        if not record.exists():
            return {
                'record_name': '',
                'record_folder_id': False,
                'items': [],
            }

        record_name = record.display_name
        safe_folder_name = self._get_safe_onedrive_folder_name(record_name)

        # -----------------------------------------------------
        # FIND ACTIVE ONEDRIVE CONFIG
        # -----------------------------------------------------

        company = (
            record.company_id
            if 'company_id' in record._fields
            else self.env.company
        )

        config = self.env['kz.onedrive.config'].search(
            [
                ('active', '=', True),
                ('company_id', '=', company.id),
            ],
            limit=1,
        )

        if not config:
            return {
                'record_name': record_name,
                'record_folder_id': False,
                'items': [],
            }

        # -----------------------------------------------------
        # FIND BUSINESS RECORD FOLDER
        # -----------------------------------------------------

        folder = self.search(
            [
                ('config_id', '=', config.id),
                ('name', '=', safe_folder_name),
                ('item_type', '=', 'folder'),
                ('res_model', '=', res_model),
                ('res_id', '=', int(res_id)),
                ('active', '=', True),
            ],
            limit=1,
        )

        if not folder:
            return {
                'record_name': record_name,
                'record_folder_id': False,
                'items': [],
            }

        # -----------------------------------------------------
        # GET CHILDREN
        # -----------------------------------------------------

        items = self.search(
            [
                ('config_id', '=', config.id),
                ('parent_item_id', '=', folder.item_id),
                ('active', '=', True),
            ],
            order='item_type, name',
        )

        return {
            'record_name': record_name,

            # IMPORTANT:
            # Send the Odoo OneDrive item ID of the
            # business-record folder to JavaScript.
            'record_folder_id': folder.id,

            'items': [
                {
                    'id': item.id,
                    'name': item.name,
                    'item_type': item.item_type,
                    'web_url': item.web_url,
                    'attachment_id': (
                        [item.attachment_id.id]
                        if item.attachment_id
                        else False
                    ),
                }
                for item in items
            ],
        }

    # ---------------------------------------------------------
    # CHATTER - UPLOAD FILES
    # ---------------------------------------------------------

    @api.model
    def upload_chatter_files(
            self,
            res_model,
            res_id,
            files,
    ):

        if not res_model or not res_id:
            raise UserError(
                _("Unable to identify the current Odoo record.")
            )

        if not files:
            raise UserError(
                _("No files were selected.")
            )

        # -----------------------------------------------------
        # GET BUSINESS RECORD
        # -----------------------------------------------------

        record = self.env[res_model].browse(int(res_id))

        if not record.exists():
            raise UserError(
                _("The selected Odoo record does not exist.")
            )

        record_name = record.display_name
        safe_folder_name = self._get_safe_onedrive_folder_name(
            record_name
        )

        # -----------------------------------------------------
        # FIND ONEDRIVE CONFIG
        # -----------------------------------------------------

        company = (
            record.company_id
            if 'company_id' in record._fields
            else self.env.company
        )

        config = self.env['kz.onedrive.config'].search(
            [
                ('active', '=', True),
                ('company_id', '=', company.id),
            ],
            limit=1,
        )

        if not config:
            raise UserError(
                _(
                    "No active OneDrive configuration "
                    "was found for this company."
                )
            )

        # -----------------------------------------------------
        # FIND OR CREATE BUSINESS RECORD FOLDER
        # -----------------------------------------------------

        record_folder = self.search(
            [
                ('config_id', '=', config.id),
                ('item_type', '=', 'folder'),
                ('res_model', '=', res_model),
                ('res_id', '=', int(res_id)),
                ('active', '=', True),
            ],
            limit=1,
        )

        if not record_folder:

            graph_folder = find_folder(
                config,
                safe_folder_name,
            )

            if not graph_folder:
                graph_folder = create_folder(
                    config,
                    safe_folder_name,
                )

            record_folder = self._create_from_onedrive_sync([{
                'name': safe_folder_name,
                'item_id': graph_folder['id'],
                'item_type': 'folder',
                'parent_item_id': (
                    graph_folder
                    .get('parentReference', {})
                    .get('id')
                ),
                'web_url': graph_folder.get('webUrl'),
                'config_id': config.id,
                'res_model': res_model,
                'res_id': int(res_id),
                'active': True,
                'sync_status': 'synced',
                'last_sync_at': fields.Datetime.now(),
            }])

        # -----------------------------------------------------
        # ENSURE BUSINESS RECORD FOLDER EXISTS IN DOCUMENTS
        # -----------------------------------------------------

        Documents = self.env['documents.document']

        def ensure_documents_folder(
                onedrive_folder,
                parent_document=False,
        ):
            """Create or reuse the Documents folder for a OneDrive folder."""

            document = Documents.search(
                [
                    ('onedrive_item_id', '=', onedrive_folder.item_id),
                    ('type', '=', 'folder'),
                ],
                limit=1,
            )

            document_values = {
                'name': onedrive_folder.name,
                'type': 'folder',
                'folder_id': (
                    parent_document.id
                    if parent_document
                    else False
                ),
                'onedrive_sync_status': 'synced',
            }

            if document:
                document.write(document_values)
            else:
                document_values.update({
                    'onedrive_item_id': onedrive_folder.item_id,
                })
                document = Documents.create(document_values)

            if onedrive_folder.document_id != document:
                onedrive_folder.document_id = document.id

            return document

        record_folder_document = ensure_documents_folder(
            record_folder
        )

        uploaded_count = 0

        # -----------------------------------------------------
        # PROCESS EACH FILE
        # -----------------------------------------------------

        for file_data in files:

            file_name = file_data.get('name')

            content = file_data.get('content')

            relative_path = (
                    file_data.get('relative_path')
                    or file_name
            )

            mime_type = (
                    file_data.get('mime_type')
                    or 'application/octet-stream'
            )

            if not file_name or not content:
                continue

            # -------------------------------------------------
            # DETERMINE FOLDER PATH
            # -------------------------------------------------

            relative_path = relative_path.replace(
                '\\',
                '/',
            )

            path_parts = [
                part
                for part in relative_path.split('/')
                if part
            ]

            if not path_parts:
                continue

            # The last part is the file name.
            actual_file_name = path_parts[-1]

            folder_parts = path_parts[:-1]

            # -------------------------------------------------
            # FIND/CREATE DESTINATION FOLDER
            # -------------------------------------------------

            parent_graph_id = record_folder.item_id

            parent_odoo_item = record_folder

            parent_document = record_folder_document

            for folder_name in folder_parts:

                existing_graph_item = find_item_in_folder(
                    config,
                    parent_graph_id,
                    folder_name,
                )

                if existing_graph_item:

                    graph_folder = existing_graph_item

                else:

                    graph_folder = create_folder_in_folder(
                        config,
                        parent_graph_id,
                        folder_name,
                    )

                existing_odoo_folder = self.search(
                    [
                        ('config_id', '=', config.id),
                        ('item_id', '=', graph_folder['id']),
                    ],
                    limit=1,
                )

                if existing_odoo_folder:

                    parent_odoo_item = existing_odoo_folder

                else:

                    parent_odoo_item = self._create_from_onedrive_sync([{
                        'name': folder_name,
                        'item_id': graph_folder['id'],
                        'item_type': 'folder',
                        'parent_item_id': parent_graph_id,
                        'web_url': graph_folder.get('webUrl'),
                        'config_id': config.id,
                        'res_model': res_model,
                        'res_id': int(res_id),
                        'active': True,
                        'sync_status': 'synced',
                        'last_sync_at': fields.Datetime.now(),
                    }])

                # Ensure the intermediate folder also exists
                # in Odoo Documents under its correct parent.
                parent_document = ensure_documents_folder(
                    parent_odoo_item,
                    parent_document,
                )

                parent_graph_id = graph_folder['id']

            # -------------------------------------------------
            # UPLOAD FILE TO ONEDRIVE
            # -------------------------------------------------

            file_content = base64.b64decode(content)

            graph_file = upload_file(
                config,
                parent_graph_id,
                actual_file_name,
                file_content,
            )

            # -------------------------------------------------
            # CREATE ODOO ATTACHMENT
            # -------------------------------------------------

            attachment = self.env[
                'ir.attachment'
            ].with_context(
                skip_onedrive_sync=True
            ).create(
                {
                    'name': actual_file_name,
                    'res_model': res_model,
                    'res_id': int(res_id),
                    'datas': content,
                    'mimetype': mime_type,
                }
            )

            # -------------------------------------------------
            # CREATE/UPDATE ONEDRIVE ITEM
            # -------------------------------------------------

            existing_item = self.search(
                [
                    ('config_id', '=', config.id),
                    ('item_id', '=', graph_file['id']),
                ],
                limit=1,
            )

            item_values = {
                'name': actual_file_name,
                'item_id': graph_file['id'],
                'item_type': 'file',
                'parent_item_id': parent_graph_id,
                'web_url': graph_file.get('webUrl'),
                'size': graph_file.get('size', 0),
                'mime_type': mime_type,
                'config_id': config.id,
                'attachment_id': attachment.id,
                'res_model': res_model,
                'res_id': int(res_id),
                'active': True,
                'sync_status': 'synced',
                'last_sync_at': fields.Datetime.now(),
                'deletion_pending': False,
            }

            if existing_item:

                onedrive_item = existing_item

                onedrive_item.write(item_values)

            else:

                onedrive_item = self._create_from_onedrive_sync([
                    item_values
                ])

            # -------------------------------------------------
            # CREATE/UPDATE CORRESPONDING DOCUMENTS FILE
            # -------------------------------------------------

            document = Documents.search(
                [
                    ('onedrive_item_id', '=', onedrive_item.item_id),
                ],
                limit=1,
            )

            document_values = {
                'name': actual_file_name,
                'type': 'binary',
                'attachment_id': attachment.id,
                'folder_id': parent_document.id,
                'onedrive_item_id': onedrive_item.item_id,
                'onedrive_sync_status': 'synced',
            }

            if document:

                document.write(document_values)

            else:

                document = Documents.create(document_values)

            # Link the OneDrive item to its Documents record.
            onedrive_item.document_id = document.id

            uploaded_count += 1

        return {
            'success': True,
            'message': _(
                "%s file(s) uploaded successfully."
            ) % uploaded_count,
        }

    @api.model
    def remove_chatter_item(self, item_id):

        if not item_id:
            return {
                'success': False,
                'message': _('OneDrive item ID is missing.'),
            }

        item = self.browse(int(item_id))

        if not item.exists():
            return {
                'success': False,
                'message': _('OneDrive item was not found.'),
            }

        if not item.item_id:
            return {
                'success': False,
                'message': _('The OneDrive item ID is missing.'),
            }

        config = item.config_id

        if not config:
            return {
                'success': False,
                'message': _('OneDrive configuration was not found.'),
            }

        try:

            # -----------------------------------------------------
            # DELETE FROM ONEDRIVE
            # -----------------------------------------------------

            delete_item(
                config,
                item.item_id,
            )

            # MARK ODOO ITEM AS PENDING DELETION

            item.write({
                'deletion_pending': True,
                'deletion_detected_at': fields.Datetime.now(),
                'sync_status': 'synced',
                'last_sync_at': fields.Datetime.now(),
            })

            return {
                'success': True,
                'message': _(
                    '"%s" was removed from OneDrive.'
                ) % item.name,
            }

        except Exception as e:

            _logger.exception(
                "Failed to remove OneDrive item %s from OneDrive.",
                item.item_id,
            )

            return {
                'success': False,
                'message': _(
                    'Unable to remove "%s" from OneDrive: %s'
                ) % (
                               item.name,
                               str(e),
                           ),
            }
