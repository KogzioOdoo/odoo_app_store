# -*- coding: utf-8 -*-

import logging

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from ..services.graph_service import get_item_content

_logger = logging.getLogger(__name__)


class OneDriveSyncApproval(models.Model):
    _name = 'kz.onedrive.sync.approval'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _description = 'OneDrive Scheduled Sync Approval'
    _order = 'create_date desc'

    name = fields.Char(
        string='Request',
        required=True,
    )

    direction = fields.Selection(
        [
            ('odoo_to_onedrive', 'Odoo Documents to OneDrive'),
            ('onedrive_to_odoo', 'OneDrive to Odoo Documents'),
        ],
        string='Synchronization Direction',
        required=True,
        index=True,
    )

    item_type = fields.Selection(
        [
            ('folder', 'Folder'),
            ('file', 'Document'),
        ],
        string='Item Type',
        required=True,
    )

    config_id = fields.Many2one(
        'kz.onedrive.config',
        string='OneDrive Configuration',
        required=True,
        ondelete='cascade',
        index=True,
    )

    mapping_id = fields.Many2one(
        'kz.onedrive.mapping',
        string='OneDrive Mapping',
        ondelete='set null',
        index=True,
    )

    document_id = fields.Many2one(
        'documents.document',
        string='Odoo Document',
        ondelete='set null',
        index=True,
    )

    onedrive_item_id = fields.Many2one(
        'kz.onedrive.item',
        string='OneDrive Item',
        ondelete='set null',
        index=True,
    )
    document_owner_id = fields.Many2one(
        'res.users',
        string='Document Owner',
        compute='_compute_document_owner',
        store=True,
    )



    responsible_user_id = fields.Many2one(
        'res.users',
        string='Responsible User',
        required=True,
        index=True,
    )

    requested_by = fields.Many2one(
        'res.users',
        string='Requested By',
        default=lambda self: self.env.user,
        readonly=True,
    )
    document_scope = fields.Selection(
        [
            ('company', 'Company'),
            ('personal', 'Personal'),
        ],
        string='Document Scope',
        readonly=True,
        index=True,
    )

    state = fields.Selection(
        [
            ('pending', 'Pending Approval'),
            ('processing', 'Processing'),
            ('approved', 'Approved'),
            ('rejected', 'Rejected'),
            ('completed', 'Completed'),
            ('failed', 'Failed'),
        ],
        string='Status',
        default='pending',
        required=True,
        index=True,
    )

    approved_by = fields.Many2one(
        'res.users',
        string='Approved By',
        readonly=True,
    )

    approved_at = fields.Datetime(
        string='Approved At',
        readonly=True,
    )

    rejected_by = fields.Many2one(
        'res.users',
        string='Rejected By',
        readonly=True,
    )

    rejected_at = fields.Datetime(
        string='Rejected At',
        readonly=True,
    )

    processed_at = fields.Datetime(
        string='Processed At',
        readonly=True,
    )

    error_message = fields.Text(
        string='Error Details',
        readonly=True,
    )

    source_key = fields.Char(
        string='Source Key',
        required=True,
        readonly=True,
        index=True,
        copy=False,
    )

    _unique_source = models.Constraint(
        'UNIQUE(source_key)',
        'An approval request already exists for this source item.',
    )

    @api.depends(
        'direction',
        'document_id',
        'document_id.create_uid',
        'onedrive_item_id',
        'onedrive_item_id.owner_user_id',
    )
    def _compute_document_owner(self):
        for approval in self:
            if approval.direction == 'odoo_to_onedrive':
                approval.document_owner_id = (
                    approval.document_id.create_uid
                    if approval.document_id else False
                )

            elif approval.direction == 'onedrive_to_odoo':
                approval.document_owner_id = (
                    approval.onedrive_item_id.owner_user_id
                    if approval.onedrive_item_id else False
                )

            else:
                approval.document_owner_id = False


    @api.model_create_multi
    def create(self, vals_list):
        ICP = self.env['ir.config_parameter'].sudo()
        Users = self.env['res.users'].sudo()

        requester_parameters = {
            'odoo_to_onedrive':
                'kz_onedrive_connector.scheduled_odoo_to_onedrive_enabled_by',
            'onedrive_to_odoo':
                'kz_onedrive_connector.scheduled_onedrive_to_odoo_enabled_by',
        }

        for vals in vals_list:
            direction = vals.get('direction')
            # Determine the document scope from its actual source.
            if not vals.get('document_scope'):
                Item = self.env['kz.onedrive.item'].sudo()

                if direction == 'onedrive_to_odoo':
                    item_id = vals.get('onedrive_item_id')

                    if item_id:
                        item = Item.browse(item_id).exists()

                        if item:
                            vals['document_scope'] = (
                                item.document_scope or False
                            )

                elif direction == 'odoo_to_onedrive':
                    mapping_id = vals.get('mapping_id')

                    if mapping_id:
                        scope_mapping = (
                            self.env['kz.onedrive.mapping']
                            .sudo()
                            .browse(mapping_id)
                            .exists()
                        )

                        if (
                            scope_mapping
                            and scope_mapping.onedrive_folder_id
                        ):
                            root_item = Item.search([
                                (
                                    'config_id',
                                    '=',
                                    scope_mapping.config_id.id,
                                ),
                                (
                                    'item_id',
                                    '=',
                                    scope_mapping.onedrive_folder_id,
                                ),
                            ], limit=1)

                            if root_item:
                                vals['document_scope'] = (
                                    root_item.document_scope or False
                                )

            # Preserve an explicitly supplied requester.
            # Otherwise, use the administrator who enabled this schedule.
            if not vals.get('requested_by') and direction in requester_parameters:
                requester_value = ICP.get_param(
                    requester_parameters[direction]
                )

                try:
                    requester_id = int(requester_value) if requester_value else False
                except (TypeError, ValueError):
                    requester_id = False

                requester = (
                    Users.browse(requester_id).exists()
                    if requester_id else False
                )

                vals['requested_by'] = requester.id if requester else False

            # Preserve existing responsible-user assignment.
            if not vals.get('responsible_user_id'):
                mapping_id = vals.get('mapping_id')
                config_id = vals.get('config_id')

                mapping = (
                    self.env['kz.onedrive.mapping'].browse(mapping_id)
                    if mapping_id else False
                )

                config = (
                    self.env['kz.onedrive.config'].browse(config_id)
                    if config_id else False
                )

                responsible = (
                    mapping.responsible_user_id
                    if mapping and mapping.responsible_user_id
                    else config.responsible_user_id if config
                    else False
                )

                if responsible:
                    vals['responsible_user_id'] = responsible.id

            # Preserve existing source-key generation.
            if not vals.get('source_key'):
                if direction == 'odoo_to_onedrive':
                    source_id = vals.get('document_id')
                    source_type = 'odoo'
                else:
                    source_id = vals.get('onedrive_item_id')
                    source_type = 'onedrive'

                if source_id and direction:
                    vals['source_key'] = (
                        f"{direction}:{source_type}:{source_id}"
                    )

        approvals = super().create(vals_list)

        # Schedule approval reminders without interrupting approval creation.
        for approval in approvals:
            try:
                with self.env.cr.savepoint():
                    approval._schedule_approval_reminders()
            except Exception:
                _logger.exception(
                    "Failed to schedule OneDrive approval reminders "
                    "for approval ID %s.",
                    approval.id,
                )

        return approvals

    def _schedule_approval_reminders(self):
        """Schedule native Odoo activities for approval recipients.

        This method does not change approval permissions or synchronization.
        """

        self.ensure_one()

        if self.state != 'pending':
            return

        ICP = self.env['ir.config_parameter'].sudo()

        direction_parameters = {
            'odoo_to_onedrive':
                'kz_onedrive_connector.scheduled_odoo_to_onedrive',
            'onedrive_to_odoo':
                'kz_onedrive_connector.scheduled_onedrive_to_odoo',
        }

        enabled_parameter = direction_parameters.get(self.direction)

        if not enabled_parameter:
            return

        # Respect the independent scheduled-action setting.
        enabled = ICP.get_param(enabled_parameter) in (
            'True', 'true', '1'
        )

        if not enabled:
            return

        recipient_ids = set()

        # Add the personal document owner or company responsible user.
        if self.document_scope == 'personal':
            if self.direction == 'odoo_to_onedrive':
                owner = self.document_id.owner_id
            else:
                owner = self.onedrive_item_id.owner_user_id

            if owner and owner.active:
                recipient_ids.add(owner.id)


        elif self.document_scope == 'company':

            responsible = self.config_id.sudo().responsible_user_id

            if (

                    responsible

                    and responsible.active

                    and responsible.has_group(

                'kz_onedrive_connector.group_onedrive_responsible'

            )

            ):
                recipient_ids.add(responsible.id)
        # Also notify the administrator who enabled this schedule.
        administrator = self.requested_by

        if administrator and administrator.active:
            recipient_ids.add(administrator.id)

        if not recipient_ids:
            _logger.warning(
                "No active reminder recipients found for approval %s.",
                self.id,
            )
            return

        # Use one consistent sudo environment for recipient operations.
        recipients = self.env['res.users'].sudo().browse(
            list(recipient_ids)
        ).exists()

        for recipient in recipients:
            # Check for an existing automated To Do activity
            # on this approval for this particular recipient.
            existing_activity = self.sudo().activity_search(
                ['mail.mail_activity_data_todo'],
                user_id=recipient.id,
                additional_domain=[
                    (
                        'summary',
                        '=',
                        'OneDrive synchronization approval pending',
                    ),
                ],
                only_automated=True,
            )

            if existing_activity:
                continue

            self.sudo().activity_schedule(
                act_type_xmlid='mail.mail_activity_data_todo',
                summary=_('OneDrive synchronization approval pending'),
                note=_(
                    'A scheduled synchronization request is waiting '
                    'for your approval. Please review the request and '
                    'approve or reject it.'
                ),
                user_id=recipient.id,
                automated=True,
            )

    def _check_responsible_user(self):
        self.ensure_one()

        user = self.env.user

        # System administrators can process every approval.
        if user.has_group('base.group_system'):
            return

        is_authorized = False

        # The creator of an Odoo document can process
        # the approval for that document.
        if (
            self.direction == 'odoo_to_onedrive'
            and self.document_id
            and self.document_id.create_uid == user
        ):
            is_authorized = True

        # Personal document owner authorization.
        if not is_authorized:
            if self.direction == 'onedrive_to_odoo':
                item = self.onedrive_item_id

                if (
                    item
                    and item.document_scope == 'personal'
                    and item.owner_user_id == user
                ):
                    is_authorized = True

            elif self.direction == 'odoo_to_onedrive':
                mapping = self.mapping_id

                if mapping and mapping.onedrive_folder_id:
                    root_item = self.env[
                        'kz.onedrive.item'
                    ].sudo().search([
                        ('config_id', '=', mapping.config_id.id),
                        ('item_id', '=', mapping.onedrive_folder_id),
                    ], limit=1)

                    if (
                        root_item
                        and root_item.document_scope == 'personal'
                        and self.document_id.owner_id == user
                    ):
                        is_authorized = True

        # Only the configured OneDrive Responsible user,
        # who also belongs to the responsible group,
        # can process Company approvals.
        if not is_authorized:
            config_responsible = (
                self.config_id.sudo().responsible_user_id
            )

            if (
                config_responsible == user
                and user.has_group(
                    'kz_onedrive_connector.group_onedrive_responsible'
                )
                and (
                    (
                        self.direction == 'onedrive_to_odoo'
                        and self.onedrive_item_id.document_scope == 'company'
                    )
                    or (
                            self.direction == 'odoo_to_onedrive'
                            and self.mapping_id
                            and self.mapping_id.onedrive_folder_id
                            and self.env['kz.onedrive.item'].sudo().search([
                        ('config_id', '=', self.config_id.id),
                        ('item_id', '=', self.mapping_id.onedrive_folder_id),
                        ('document_scope', '=', 'company'),
                    ], limit=1)
                    )
                )
            ):
                is_authorized = True

        if not is_authorized:
            raise UserError(_(
                "You are not authorized to process this scheduled "
                "synchronization request."
            ))

    def _complete_approval_reminders(self):
        """Complete only the automated reminders created for this approval."""

        self.ensure_one()

        try:
            with self.env.cr.savepoint():
                activities = self.env['mail.activity'].sudo().search([
                    ('res_model', '=', self._name),
                    ('res_id', '=', self.id),
                    ('activity_type_id', '=',
                     self.env.ref('mail.mail_activity_data_todo').id),
                    ('summary', '=',
                     'OneDrive synchronization approval pending'),
                    ('automated', '=', True),
                ])

                if activities:
                    activities.action_feedback(
                        feedback=_(
                            'OneDrive synchronization approval has been resolved.'
                        )
                    )

        except Exception:
            _logger.exception(
                "Failed to complete OneDrive approval reminders "
                "for approval ID %s.",
                self.id,
            )


    def action_approve(self):
        """Approve and execute the scheduled creation request."""

        for request in self:
            request._check_responsible_user()

            if request.state != 'pending':
                raise UserError(_(
                    "Only pending requests can be approved."
                ))

            request.write({
                'state': 'processing',
                'approved_by': self.env.user.id,
                'approved_at': fields.Datetime.now(),
                'error_message': False,
            })

            try:
                # Roll back partial Odoo database changes if execution fails.
                with self.env.cr.savepoint():
                    request._execute_approved_request()

            except Exception as error:
                _logger.exception(
                    "Scheduled OneDrive approval execution failed. "
                    "Request ID: %s",
                    request.id,
                )

                request.write({
                    'state': 'failed',
                    'processed_at': fields.Datetime.now(),
                    'error_message': str(error),
                })


            else:

                request.write({

                    'state': 'completed',

                    'processed_at': fields.Datetime.now(),

                    'error_message': False,

                })

                request._complete_approval_reminders()

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('OneDrive Approval'),
                'message': _(
                    'Approval processing has finished. '
                    'Check the request status for details.'
                ),
                'type': 'success',
                'sticky': True,
                'next': {
                    'type': 'ir.actions.client',
                    'tag': 'reload',
                },
            },
        }

    def action_reject(self):
        """Reject a scheduled creation request."""

        for request in self:
            request._check_responsible_user()

            if request.state != 'pending':
                raise UserError(_(
                    "Only pending requests can be rejected."
                ))

            request.write({
                'state': 'rejected',
                'rejected_by': self.env.user.id,
                'rejected_at': fields.Datetime.now(),
            })
            request._complete_approval_reminders()

        return {
            'type': 'ir.actions.client',
            'tag': 'reload',
        }

    def _execute_approved_request(self):
        """Execute creation only after explicit approval."""

        self.ensure_one()

        if self.direction == 'odoo_to_onedrive':
            self._execute_odoo_to_onedrive()

        elif self.direction == 'onedrive_to_odoo':
            self._execute_onedrive_to_odoo()

        else:
            raise UserError(_(
                "Unsupported synchronization direction."
            ))

    def _execute_odoo_to_onedrive(self):
        """Create an approved Odoo folder or document in OneDrive."""

        self.ensure_one()

        document = self.document_id.exists()
        mapping = self.mapping_id.exists()

        if not document:
            raise UserError(_("The Odoo document no longer exists."))

        if not mapping:
            raise UserError(_("The OneDrive mapping no longer exists."))

        if mapping.config_id != self.config_id:
            raise UserError(_("The mapping configuration has changed."))

        if self.item_type == 'folder':
            if document.type != 'folder':
                raise UserError(_("The selected item is not a folder."))

            if document.onedrive_item_id:
                return

            mapping._sync_folder_to_onedrive(document)

        elif self.item_type == 'file':
            if document.type == 'folder':
                raise UserError(_("The selected item is not a document."))

            if document.onedrive_item_id:
                return

            mapping._sync_document_to_onedrive(document)

    def _execute_onedrive_to_odoo(self):
        """Create an approved OneDrive folder or document in Odoo."""

        self.ensure_one()

        item = self.onedrive_item_id.exists()

        if not item:
            raise UserError(_("The OneDrive item no longer exists."))

        if item.config_id != self.config_id:
            raise UserError(_("The OneDrive configuration has changed."))

        if not item.item_id:
            raise UserError(_("The OneDrive item ID is missing."))

        if self.item_type == 'folder':
            if item.item_type != 'folder':
                raise UserError(_("The selected OneDrive item is not a folder."))

            item._sync_document_folder()

        elif self.item_type == 'file':
            if item.item_type != 'file':
                raise UserError(_("The selected OneDrive item is not a file."))

            response = get_item_content(
                item.config_id,
                item.item_id,
            )

            item._sync_file_attachment(response)
