# -*- coding: utf-8 -*-

from odoo import fields, models, _
from odoo.exceptions import UserError, AccessError


class KzOnedriveDocumentShareWizard(models.TransientModel):
    _name = 'kz.onedrive.document.share.wizard'
    _description = 'Share OneDrive Document or Directory'

    document_id = fields.Many2one(
        'documents.document',
        string='Document',
        readonly=True,
    )
    document_ids = fields.Many2many(
        'documents.document',
        string='Documents',
        readonly=True,
    )

    directory_id = fields.Many2one(
        'kz.onedrive.document.directory',
        string='Directory',
        readonly=True,
    )
    onedrive_item_id = fields.Many2one(
        'kz.onedrive.item',
        string='OneDrive Item',
        readonly=True,
    )

    partner_ids = fields.Many2many(
        'res.partner',
        string='Recipients',
        required=True,
    )

    subject = fields.Char(
        string='Subject',
        required=True,
        default='Shared OneDrive Item',
    )

    message = fields.Text(
        string='Message',
        default='I am sharing a OneDrive item with you.',
    )

    def action_send_email(self):
        self.ensure_one()

        # ---------------------------------------------------------
        # VALIDATE SHARE TARGET
        # ---------------------------------------------------------

        target_count = sum([
            bool(self.document_id),
            bool(self.document_ids),
            bool(self.directory_id),
            bool(self.onedrive_item_id),
        ])

        if target_count == 0:
            raise UserError(
                _("No document, directory, or OneDrive item was selected.")
            )

        if target_count > 1:
            raise UserError(
                _("Please select only one share target.")
            )

        if not self.partner_ids:
            raise UserError(
                _("Please select at least one recipient.")
            )

        recipients = self.partner_ids.filtered(
            lambda partner: partner.email
        )

        if not recipients:
            raise UserError(
                _("None of the selected recipients have an email address.")
            )

        # ---------------------------------------------------------
        # BULK SHARE ODOO DOCUMENTS
        # ---------------------------------------------------------

        if self.document_ids:

            # Build one email body containing all selected documents.
            body = """
                <p>%s</p>

                <p>
                    <strong>Shared Documents:</strong>
                </p>
            """ % (self.message or '')

            attachments = self.env['ir.attachment']

            for document in self.document_ids:

                body += """
                    <p>
                        <strong>%s</strong>
                    </p>
                """ % document.name

                # Get OneDrive URL when the Odoo document
                # is linked to a OneDrive item.
                if document.onedrive_item_id:

                    onedrive_item = self.env['kz.onedrive.item'].search([
                        ('item_id', '=', document.onedrive_item_id),
                        ('active', '=', True),
                    ], limit=1)

                    if onedrive_item and onedrive_item.web_url:
                        body += """
                            <p>
                                <a href="%s">Open in OneDrive</a>
                            </p>
                        """ % onedrive_item.web_url

                # Collect attachments for the same email.
                if document.attachment_id:
                    attachments |= document.attachment_id

            # ---------------------------------------------------------
            # SEND ONE EMAIL PER RECIPIENT
            # ---------------------------------------------------------

            sent_count = 0

            for partner in recipients:

                mail_values = {
                    'subject': self.subject,
                    'body_html': body,
                    'email_to': partner.email,
                }

                if attachments:
                    mail_values['attachment_ids'] = [
                        (6, 0, attachments.ids)
                    ]

                self.env['mail.mail'].sudo().create(
                    mail_values
                ).send()

                sent_count += 1

            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Documents Shared'),
                    'message': _(
                        '%s document(s) shared successfully.'
                    ) % len(self.document_ids),
                    'type': 'success',
                    'sticky': False,
                    'next': {
                        'type': 'ir.actions.act_window_close',
                    },
                },
            }

        # ---------------------------------------------------------
        # SINGLE DOCUMENT
        # ---------------------------------------------------------

        attachment = False
        share_url = False
        item_name = False

        if self.document_id:

            document = self.document_id
            item_name = document.name

            if not document.attachment_id:
                raise UserError(
                    _("The selected document does not have an attachment.")
                )

            attachment = document.attachment_id

            if document.onedrive_item_id:

                onedrive_item = self.env['kz.onedrive.item'].search([
                    ('item_id', '=', document.onedrive_item_id),
                    ('active', '=', True),
                ], limit=1)

                if onedrive_item:
                    share_url = onedrive_item.web_url

        # ---------------------------------------------------------
        # SHARE CUSTOM DIRECTORY
        # ---------------------------------------------------------

        elif self.directory_id:

            directory = self.directory_id

            item_name = directory.name

            if directory.document_scope == 'personal':

                # Only the Personal directory owner or an administrator

                # can share the directory.

                if not (

                        directory._is_directory_admin()

                        or directory.owner_user_id.id == self.env.uid

                ):
                    raise AccessError(

                        _("You can share only your own Personal directories.")

                    )

                # Find the corresponding Odoo Documents folder.

                document_folder = self.env['documents.document'].search([

                    ('type', '=', 'folder'),

                    ('onedrive_directory_id', '=', directory.id),

                ], limit=1)

                if not document_folder:
                    raise UserError(

                        _("The corresponding Odoo Documents folder was not found.")

                    )

                # Grant recipients view access to the folder

                # and propagate access to its contents.

                access_partners = {

                    partner: ('view', False)

                    for partner in recipients

                }

                document_folder.action_update_access_rights(

                    access_internal='none',

                    access_via_link='none',

                    is_access_via_link_hidden=True,

                    partners=access_partners,

                    no_propagation=False,

                )


            elif directory.document_scope == 'company':

                # Preserve existing Company directory sharing.

                if not directory.onedrive_item_id:
                    raise UserError(

                        _("This directory is not linked to a OneDrive folder.")

                    )

                share_url = directory.onedrive_item_id.web_url

                if not share_url:
                    raise UserError(

                        _("This directory does not have a OneDrive URL.")

                    )


            else:

                raise UserError(

                    _("Invalid document scope.")

                )

        # ---------------------------------------------------------
        # SHARE ONEDRIVE ITEM
        # ---------------------------------------------------------

        elif self.onedrive_item_id:

            onedrive_item = self.onedrive_item_id
            item_name = onedrive_item.name

            if not onedrive_item.active:
                raise UserError(
                    _("This OneDrive item is no longer active.")
                )

            # The Share action already verified that the item
            # has a OneDrive URL.
            share_url = onedrive_item.web_url

            if not share_url:
                raise UserError(
                    _("This OneDrive item does not have a sharing URL.")
                )

        # ---------------------------------------------------------
        # BUILD EMAIL
        # ---------------------------------------------------------

        body = """
            <p>%s</p>

            <p>
                <strong>Shared Item:</strong> %s
            </p>
        """ % (
            self.message or '',
            item_name,
        )

        if share_url:
            body += """
                <p>
                    <a href="%s" target="_blank">Open in OneDrive</a>
                </p>
            """ % share_url

        # ---------------------------------------------------------
        # SEND EMAIL
        # ---------------------------------------------------------

        sent_count = 0

        for partner in recipients:

            mail_values = {
                'subject': self.subject,
                'body_html': body,
                'email_to': partner.email,
            }

            if attachment:
                mail_values['attachment_ids'] = [
                    (4, attachment.id)
                ]

            self.env['mail.mail'].sudo().create(
                mail_values
            ).send()

            sent_count += 1

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Shared Successfully'),
                'message': (
                    _('The Personal directory was shared successfully.')
                    if self.directory_id
                       and self.directory_id.document_scope == 'personal'
                    else _('The OneDrive item was shared successfully.')
                ),
                'type': 'success',
                'sticky': False,
                'next': {
                    'type': 'ir.actions.act_window_close',
                },
            },
        }

    def action_open_wizard(self):
        self.ensure_one()

        return {
            'type': 'ir.actions.act_window',
            'name': _('Share Documents'),
            'res_model': 'kz.onedrive.document.share.wizard',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }
