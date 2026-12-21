# -*- coding: utf-8 -*-

from odoo import http
from odoo.http import request
from odoo.addons.mail.controllers.attachment import AttachmentController


class OneDriveAttachmentController(AttachmentController):

    @http.route()
    def mail_attachment_upload(
        self, ufile, thread_id, thread_model, is_pending=False, **kwargs
    ):
        # Prevent ordinary Odoo Chatter uploads from triggering
        # automatic OneDrive business-record folder creation.
        request.update_context(skip_onedrive_sync=True)

        return super().mail_attachment_upload(
            ufile,
            thread_id,
            thread_model,
            is_pending=is_pending,
            **kwargs
        )
