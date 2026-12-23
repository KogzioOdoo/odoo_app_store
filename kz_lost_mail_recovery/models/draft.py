import base64
import hashlib
import json

from email.utils import getaddresses
from markupsafe import Markup

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError


class LostDraft(models.Model):
    """A reply, reply-all or forward that can be saved and resumed. Odoo 19 has no message drafts."""
    _name = 'kz.lost.draft'
    _description = 'Lost Email Draft'
    _order = 'write_date desc, id desc'
    _rec_name = 'subject'

    message_id = fields.Many2one('kz.lost.message', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='message_id.company_id', store=True, index=True)
    author_id = fields.Many2one('res.users', required=True, default=lambda self: self.env.user, ondelete='restrict', index=True)
    composition = fields.Selection([
        ('reply', 'Reply'), ('reply_all', 'Reply All'), ('forward', 'Forward'),
    ], required=True, readonly=True)
    state = fields.Selection([('draft', 'Draft'), ('sent', 'Sent')], default='draft', required=True, index=True, readonly=True)
    subject = fields.Char(required=True)
    body = fields.Html(sanitize=True, sanitize_style=False)
    recipient_emails = fields.Text(string='Recipients', help='Comma-separated addresses. These are the people the email is sent to.')
    partner_ids = fields.Many2many('res.partner', 'kz_lost_draft_partner_rel', 'draft_id', 'partner_id', string='Contacts')
    file_ids = fields.One2many('kz.lost.draft.file', 'draft_id', string='Attachments')
    attachment_note = fields.Char(readonly=True)
    sent_at = fields.Datetime(readonly=True, copy=False)

    @api.model
    def _open_composer(self, message, composition):
        message.ensure_one()
        message._require_manager()
        if composition not in ('reply', 'reply_all', 'forward'):
            raise UserError(_('Choose reply, reply all or forward.'))
        existing = self.search([
            ('message_id', '=', message.id), ('composition', '=', composition),
            ('state', '=', 'draft'), ('author_id', '=', self.env.uid),
        ], limit=1)
        if not existing:
            existing = self.create(self._values_for(message, composition))
            if composition == 'forward':
                existing._copy_original_files()
        return {'type': 'ir.actions.act_window', 'name': _('Email Draft'), 'res_model': self._name,
                'res_id': existing.id, 'view_mode': 'form', 'target': 'new'}

    @api.model
    def _values_for(self, message, composition):
        if composition == 'forward':
            subject = 'Fwd: %s' % (message.subject or '')
            emails = ''
            partners = message.env['res.partner']
        elif composition == 'reply_all':
            subject = 'Re: %s' % (message.subject or '')
            source = ' , '.join(filter(None, [message.sender, message.recipient_to, message.recipient_cc]))
            emails = message._draft_addresses(source)
            partners = message._known_partners(source)
        else:
            subject = 'Re: %s' % (message.subject or '')
            emails = message._draft_addresses(message.sender)
            partners = message._known_partners(message.sender)
        return {
            'message_id': message.id, 'composition': composition, 'subject': subject[:512] or _('(No subject)'),
            'body': message._quoted_body(), 'recipient_emails': emails,
            'partner_ids': [(6, 0, partners.ids)], 'author_id': self.env.uid,
        }

    def _copy_original_files(self):
        self.ensure_one()
        skipped = 0
        values = []
        for part in self.message_id.attachment_ids:
            payload = base64.b64decode(part.with_context(bin_size=False).content or b'')
            if len(payload) != part.size or hashlib.sha256(payload).hexdigest() != part.checksum:
                skipped += 1
                continue
            values.append({
                'draft_id': self.id, 'name': part.name, 'mimetype': part.mimetype,
                'content': base64.b64encode(payload), 'checksum': hashlib.sha256(payload).hexdigest(),
                'size': len(payload),
            })
        if values:
            self.env['kz.lost.draft.file'].create(values)
        if skipped:
            self.attachment_note = _('%s original attachment(s) failed the integrity check and were left out.') % skipped

    def write(self, vals):
        if not self.env.su and any(draft.state != 'draft' for draft in self) and set(vals) - {'state', 'sent_at'}:
            raise UserError(_('Sent drafts cannot be changed.'))
        return super().write(vals)

    @api.onchange('partner_ids')
    def _onchange_partner_ids(self):
        current = {addr.strip().lower() for _name, addr in getaddresses([self.recipient_emails or '']) if '@' in addr}
        extra = []
        for partner in self.partner_ids:
            email = (partner.email or '').strip()
            if email and '@' in email and email.lower() not in current:
                extra.append(email)
                current.add(email.lower())
        if extra:
            self.recipient_emails = ', '.join(filter(None, [self.recipient_emails, ', '.join(extra)]))

    def _recipients(self):
        self.ensure_one()
        own = {addr.lower() for addr in self.env['res.company'].sudo().search([]).mapped('email') if addr}
        found = []
        seen = set()
        for _name, addr in getaddresses([self.recipient_emails or '']):
            key = addr.strip().lower()
            if '@' not in addr or key in own or key in seen:
                continue
            seen.add(key)
            found.append(addr.strip())
            if len(found) >= 50:
                break
        return found

    def _outgoing_attachments(self):
        self.ensure_one()
        files = self.env['ir.attachment']
        for part in self.file_ids:
            payload = base64.b64decode(part.with_context(bin_size=False).content or b'')
            if len(payload) != part.size or hashlib.sha256(payload).hexdigest() != part.checksum:
                raise UserError(_('An attachment failed its integrity check and was not sent.'))
            files |= self.env['ir.attachment'].create({
                'name': part.name, 'datas': base64.b64encode(payload), 'mimetype': part.mimetype or 'application/octet-stream',
                'res_model': 'mail.compose.message', 'res_id': 0, 'public': False,
            })
        return files

    def action_save(self):
        self.ensure_one()
        self.message_id._require_manager()
        if self.state != 'draft':
            raise UserError(_('This draft was already sent.'))
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'title': _('Lost Email Recovery'), 'type': 'success', 'sticky': False,
                           'message': _('Draft saved. Resume it from Email Drafts or from this lost email.')}}

    def action_discard(self):
        self.ensure_one()
        self.message_id._require_manager()
        if self.state != 'draft':
            raise UserError(_('Sent drafts are kept.'))
        self.unlink()
        return {'type': 'ir.actions.act_window_close'}

    def action_resume(self):
        self.ensure_one()
        self.message_id._require_manager()
        if self.state != 'draft':
            raise UserError(_('Only open drafts can be resumed.'))
        return {'type': 'ir.actions.act_window', 'name': _('Email Draft'), 'res_model': self._name,
                'res_id': self.id, 'view_mode': 'form', 'target': 'new'}

    def action_send(self):
        self.ensure_one()
        self.message_id._require_manager()
        if self.state != 'draft':
            raise UserError(_('This draft was already sent.'))
        if self.message_id.company_id and self.message_id.company_id not in self.env.companies:
            raise AccessError(_('This email belongs to a company you cannot use.'))
        recipients = self._recipients()
        if not recipients:
            raise UserError(_('Enter at least one recipient address.'))
        subject = ' '.join((self.subject or '').split())[:512] or _('(No subject)')
        body = self.body or ''
        if not body:
            raise UserError(_('Write a message before sending.'))
        email_from = self.env.user.email_formatted or self.env['kz.lost.rule']._notice_sender(self.message_id.company_id)
        if not email_from:
            raise UserError(_('Set your email address or the company email before sending.'))
        kind = dict(self._fields['composition'].selection)[self.composition]
        with self.env.cr.savepoint():
            attachments = self._outgoing_attachments()
            self.message_id.with_context(mail_create_nosubscribe=True, mail_post_autofollow=False).message_post(
                body=Markup(body), subject=subject, message_type='comment', subtype_xmlid='mail.mt_note',
                attachment_ids=attachments.ids)
            headers = {}
            references = False
            original = self.message_id.original_message_id
            if self.composition != 'forward' and original:
                references = ' '.join(filter(None, [self.message_id.references, original]))[:9000]
                headers = {'In-Reply-To': original, 'References': references}
            mail_vals = {
                'subject': subject, 'body_html': Markup(body), 'email_from': email_from,
                'email_to': ', '.join(recipients), 'auto_delete': True,
                'attachment_ids': [(6, 0, attachments.ids)],
            }
            mail_fields = self.env['mail.mail']._fields
            if references and 'references' in mail_fields:
                mail_vals['references'] = references
            if headers and 'headers' in mail_fields:
                mail_vals['headers'] = json.dumps(headers)
            self.env['mail.mail'].sudo().create(mail_vals)
            self.write({'state': 'sent', 'sent_at': fields.Datetime.now()})
            self.message_id._log('reply', _('Queued %(kind)s to %(count)s recipient(s).', kind=kind, count=len(recipients)))
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'title': _('Lost Email Recovery'), 'message': _('The email was queued for delivery.'),
                           'type': 'success', 'sticky': False, 'next': {'type': 'ir.actions.act_window_close'}}}


class LostDraftFile(models.Model):
    _name = 'kz.lost.draft.file'
    _description = 'Lost Email Draft Attachment'

    draft_id = fields.Many2one('kz.lost.draft', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='draft_id.company_id', store=True, index=True)
    name = fields.Char(required=True, default='attachment')
    mimetype = fields.Char(default='application/octet-stream')
    content = fields.Binary(attachment=False, required=True)
    checksum = fields.Char(readonly=True)
    size = fields.Integer(readonly=True)

    @api.model
    def _stamp(self, vals):
        if 'content' not in vals:
            return vals
        payload = base64.b64decode(vals.get('content') or b'')
        vals = dict(vals)
        vals['checksum'] = hashlib.sha256(payload).hexdigest()
        vals['size'] = len(payload)
        vals.setdefault('name', 'attachment')
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([self._stamp(vals) for vals in vals_list])

    def write(self, vals):
        return super().write(self._stamp(vals) if 'content' in vals else vals)
