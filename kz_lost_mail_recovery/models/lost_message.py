import base64
import hashlib
import logging
import re
from datetime import timedelta, timezone
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses, parseaddr, parsedate_to_datetime

from lxml import html
from markupsafe import Markup, escape

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError
from .settings import PREFIX, addresses

_logger = logging.getLogger(__name__)
MAX_BYTES = 15 * 1024 * 1024
MAX_PARTS = 100


class RecoveryFailure(ValidationError):
    # A controlled failure category safe to display in the recovery queue.

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class DestinationDenied(AccessError):
    # Module-authored routing refusal whose message is safe to show to the user.
    pass


_ALLOWED_TAGS = {
    'div', 'p', 'br', 'span', 'b', 'strong', 'i', 'em', 'u', 'ul', 'ol', 'li', 'blockquote', 'pre',
    'table', 'thead', 'tbody', 'tr', 'td', 'th', 'h1', 'h2', 'h3', 'h4', 'hr', 'a', 'img',
}
_DROP_TAGS = {'script', 'style', 'iframe', 'object', 'svg', 'form', 'head', 'link', 'meta', 'base'}
_STYLE_PROPS = {
    'color', 'background-color', 'font-weight', 'font-style', 'text-align', 'text-decoration',
    'margin', 'padding', 'border', 'width', 'height', 'vertical-align',
}
_BODY_LIMIT = 1_000_000


def _safe_style(value):
    kept = []
    for chunk in (value or '').split(';'):
        if ':' not in chunk:
            continue
        prop, _, raw = chunk.partition(':')
        prop = prop.strip().lower()
        raw = ' '.join(raw.strip().split())
        if prop not in _STYLE_PROPS or not raw or len(raw) > 80:
            continue
        if re.search(r'url\s*\(|expression|javascript|@import|behavior|-moz-binding', raw, re.I):
            continue
        kept.append('%s: %s' % (prop, raw))
    return '; '.join(kept)


def _safe_href(value):
    href = (value or '').strip()
    if len(href) > 2000 or not re.match(r'^(https?://|mailto:)[^\s<>"\']+$', href, re.I):
        return None
    if href.lower().startswith(('javascript', 'data:')):
        return None
    return href


def _part_text(part):
    if part is None:
        return ''
    try:
        return part.get_content() or ''
    except (LookupError, ValueError, TypeError, KeyError):
        return ''


def safe_body(part):
    # Links, basic layout and inline images are kept. Scripts, remote images and event handlers are not.
    if not part:
        return ''
    content = _part_text(part)
    if part.get_content_type() != 'text/html':
        return str(Markup('<pre style="white-space:pre-wrap">%s</pre>') % escape(content))
    try:
        root = html.fragment_fromstring(content or '', create_parent='div')
    except (html.etree.ParserError, ValueError, TypeError):
        return str(Markup('<pre style="white-space:pre-wrap">%s</pre>') % escape(content))
    for node in reversed(list(root.iterdescendants())):
        if not isinstance(node.tag, str):
            node.drop_tree() if hasattr(node, 'drop_tree') else node.getparent().remove(node)
            continue
        tag = node.tag.lower()
        if tag in _DROP_TAGS:
            node.drop_tree()
            continue
        if tag == 'img':
            src = (node.get('src') or '').strip()
            alt = ' '.join((node.get('alt') or '').split())[:200]
            node.attrib.clear()
            if src.lower().startswith('cid:') and len(src) <= 512:
                node.set('src', src)
                if alt:
                    node.set('alt', alt)
            else:
                node.tag = 'span'
                if alt and not (node.text or '').strip():
                    node.text = alt
            continue
        if tag == 'a':
            href = _safe_href(node.get('href'))
            node.attrib.clear()
            if href:
                node.set('href', href)
                node.set('rel', 'nofollow noopener noreferrer')
            else:
                node.drop_tag()
            continue
        if tag not in _ALLOWED_TAGS:
            node.drop_tag()
            continue
        style = _safe_style(node.get('style'))
        span = {}
        if tag in ('td', 'th'):
            for key in ('colspan', 'rowspan'):
                value = node.get(key)
                if value and value.isdigit() and 0 < int(value) <= 50:
                    span[key] = value
        node.attrib.clear()
        if style:
            node.set('style', style)
        for key, value in span.items():
            node.set(key, value)
    return html.tostring(root, encoding='unicode')[:_BODY_LIMIT]


def parse_mime(raw):
    if not raw or len(raw) > MAX_BYTES:
        raise ValidationError(_('Message exceeds the supported 15 MiB capture limit.'))
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    if len(list(msg.walk())) > MAX_PARTS:
        raise ValidationError(_('Message contains too many MIME parts.'))
    if msg.get_content_type() == 'multipart/report':
        raise ValidationError(_('Delivery reports are not eligible for recovery.'))
    date = False
    try:
        if msg.get('Date'):
            date = parsedate_to_datetime(str(msg['Date']))
            date = date.replace(tzinfo=timezone.utc) if date.tzinfo is None else date.astimezone(timezone.utc)
            date = date.replace(tzinfo=None)
    except (ValueError, TypeError, OverflowError):
        date = False
    attachments = []
    html_part = msg.get_body(preferencelist=('html',))
    plain_part = msg.get_body(preferencelist=('plain',))
    body = html_part or plain_part
    plain = _part_text(plain_part)
    source = _part_text(html_part)
    if len(plain) > _BODY_LIMIT:
        plain = plain[:_BODY_LIMIT] + '\n[truncated]'
    if len(source) > _BODY_LIMIT:
        source = source[:_BODY_LIMIT] + '\n[truncated]'
    for part in msg.walk():
        if part.is_multipart() or part is body or part is plain_part or part is html_part:
            continue
        if part.get_filename() or part.get_content_disposition() in ('attachment', 'inline') or part.get_content_type() not in ('text/plain', 'text/html'):
            payload = part.get_payload(decode=True) or b''
            name = re.split(r'[/\\]', part.get_filename() or 'attachment')[-1][:240] or 'attachment'
            content_id = str(part.get('Content-ID') or '').strip().strip('<>')[:240]
            attachments.append((name, part.get_content_type(), payload, content_id))
    index = re.sub(r'\s+', '', str(msg.get('Thread-Index') or ''))
    return {
        'thread_topic': str(msg.get('Thread-Topic') or '')[:512],
        # The first 22 bytes (28 base64 characters) of an Outlook Thread-Index identify a conversation.
        'thread_key': index[:28] if len(index) >= 28 else False,
        'subject': str(msg.get('Subject') or '(No subject)')[:512],
        'sender': str(msg.get('From') or '')[:512],
        'recipient_to': str(msg.get('To') or ''),
        'recipient_cc': str(msg.get('Cc') or ''),
        'recipient_bcc': str(msg.get('Bcc') or ''),
        'original_message_id': str(msg.get('Message-ID') or '')[:998],
        'references': str(msg.get('References') or ''),
        'in_reply_to': str(msg.get('In-Reply-To') or ''),
        'sent_date': date,
        'body': safe_body(body),
        'body_plain': plain,
        'body_source': source,
    }, attachments


class LostMessage(models.Model):
    _name = 'kz.lost.message'
    _inherit = ['mail.thread']
    _description = 'Lost Email'
    _rec_name = 'subject'
    _order = 'received_at desc, id desc'
    # Native reply and forward reuse the standard composer; message_post below limits it to managers.
    _mail_post_access = 'read'

    subject = fields.Char(required=True, readonly=True)
    sender = fields.Char(readonly=True, index=True)
    author_id = fields.Many2one('res.partner', readonly=True, ondelete='set null')
    recipient_to = fields.Text(string='To', readonly=True)
    recipient_cc = fields.Text(string='Cc', readonly=True)
    recipient_bcc = fields.Text(string='Bcc', readonly=True, groups=PREFIX + 'group_admin')
    original_message_id = fields.Char(readonly=True, index=True)
    references = fields.Text(readonly=True)
    in_reply_to = fields.Char(readonly=True)
    sent_date = fields.Datetime(readonly=True)
    received_at = fields.Datetime(default=fields.Datetime.now, required=True, readonly=True, index=True)
    # Cleaned before it is stored: links, layout and inline images stay; scripts and remote images do not.
    body = fields.Html(readonly=True, sanitize=False)
    body_plain = fields.Text(string='Plain Text', readonly=True)
    body_source = fields.Text(string='Original HTML Source', readonly=True, groups=PREFIX + 'group_admin',
                              help='Unrendered HTML part as received. Recovery administrators only.')
    raw_mime = fields.Binary(string='Original Email (.eml)', attachment=False, readonly=True, groups=PREFIX + 'group_admin')
    raw_filename = fields.Char(default='original.eml', readonly=True)
    fingerprint = fields.Char(required=True, readonly=True, copy=False)
    scope_key = fields.Char(required=True, readonly=True, copy=False)
    company_id = fields.Many2one('res.company', readonly=True, index=True, ondelete='restrict')
    owner_id = fields.Many2one('res.users', string='Assigned To', readonly=True, index=True, ondelete='set null')
    state = fields.Selection([('pending', 'Pending'), ('processing', 'In Progress'), ('recovered', 'Recovered'), ('failed', 'Failed'), ('ignored', 'Ignored')], default='pending', required=True, readonly=True, index=True)
    failure_category = fields.Selection([
        ('unrouted', 'No Route'), ('catchall', 'Unmatched Catchall'), ('alias', 'Alias Rejected'),
        ('loop', 'Mail Loop'), ('processing', 'Processing Error'), ('manual', 'Manual Import'),
    ], readonly=True)
    failure_reason = fields.Char(readonly=True)
    failure_code = fields.Selection([
        ('duplicate', 'Duplicate Message-ID'), ('attachment', 'Attachment Integrity'),
        ('access', 'Access Denied'), ('validation', 'Recovery Validation'),
    ], readonly=True, index=True, copy=False)
    gateway = fields.Char(readonly=True)
    fetchmail_server_id = fields.Integer(string='Fetchmail Server ID', readonly=True, index=True, copy=False)
    fetchmail_server_name = fields.Char(string='Fetchmail Server', readonly=True, copy=False)
    raw_is_original = fields.Boolean(string='Exact Original MIME', readonly=True, copy=False,
        help='The stored file is the exact received bytes. When this is off, the message was reserialized before storage.')
    mail_type = fields.Selection([('email', 'Incoming Email'), ('comment', 'Comment'), ('notification', 'Notification')],
                                 string='Message Type', default='email', readonly=True)
    route_subtype_id = fields.Many2one('mail.message.subtype', string='Recovered Subtype', readonly=True)
    thread_topic = fields.Char(readonly=True)
    thread_key = fields.Char(readonly=True, index=True)
    attachment_warning = fields.Char(readonly=True)
    pending_hours = fields.Float(string='Pending Age (Hours)', compute='_compute_pending_hours')
    destination_name = fields.Char(compute='_compute_destination_name')
    failure_guidance = fields.Char(compute='_compute_failure_guidance')
    conversation_ids = fields.Many2many('kz.lost.message', string='Conversation', compute='_compute_conversation')
    escalated_at = fields.Datetime(readonly=True, copy=False)
    discuss_alerted = fields.Boolean(readonly=True, default=False, index=True, copy=False)
    attachment_ids = fields.One2many('kz.lost.attachment', 'message_id', readonly=True)
    attachment_count = fields.Integer(compute='_compute_attachment_count', store=True)
    recovered_message_id = fields.Many2one('mail.message', readonly=True, ondelete='set null', groups=PREFIX + 'group_admin')
    destination_model = fields.Char(readonly=True, index=True)
    destination_id = fields.Integer(readonly=True)
    routed_at = fields.Datetime(readonly=True, index=True)
    routed_by = fields.Many2one('res.users', readonly=True)
    route_mode = fields.Selection([('manual', 'Manual'), ('bulk', 'Bulk'), ('automatic', 'Automatic')], readonly=True)
    recovery_hours = fields.Float(readonly=True, aggregator='avg')
    attempts = fields.Integer(readonly=True, default=0)
    last_auto_check = fields.Datetime(string='Last Automatic Check', readonly=True, index=True, copy=False)
    auto_status = fields.Selection([
        ('no_match', 'No Matching Rule'), ('conflict', 'Rule Conflict'),
        ('blocked', 'Destination Blocked'), ('failed', 'Retry Eligible'),
        ('limit', 'Retry Limit Reached'), ('routed', 'Automatically Recovered'),
    ], string='Automation Status', readonly=True, index=True, copy=False)
    auto_detail = fields.Char(string='Automation Details', readonly=True, copy=False)
    next_retry_at = fields.Datetime(string='Next Automatic Retry', readonly=True, index=True, copy=False,
        help='Next eligible automated attempt, if auto-routing is enabled and a rule matches.')
    capture_alerted = fields.Boolean(readonly=True, default=False, index=True, copy=False)
    last_reminder = fields.Datetime(readonly=True)
    history_ids = fields.One2many('kz.lost.history', 'message_id', readonly=True)
    draft_ids = fields.One2many('kz.lost.draft', 'message_id', string='Drafts', groups=PREFIX + 'group_manager')
    draft_count = fields.Integer(compute='_compute_draft_count', groups=PREFIX + 'group_manager')
    _dedup = models.Constraint('UNIQUE(scope_key, fingerprint)', 'This incoming email has already been captured.')

    @api.depends('draft_ids.state')
    def _compute_draft_count(self):
        for rec in self:
            rec.draft_count = len(rec.draft_ids.filtered(lambda draft: draft.state == 'draft'))

    @api.depends('attachment_ids')
    def _compute_attachment_count(self):
        for rec in self:
            rec.attachment_count = len(rec.attachment_ids)

    @api.depends('received_at', 'state')
    def _compute_pending_hours(self):
        now = fields.Datetime.now()
        for rec in self:
            unresolved = rec.state in ('pending', 'failed') and rec.received_at
            rec.pending_hours = (now - rec.received_at).total_seconds() / 3600.0 if unresolved else 0.0

    @api.depends('destination_model', 'destination_id')
    def _compute_destination_name(self):
        for rec in self:
            name = False
            if rec.destination_model and rec.destination_model in self.env and rec.destination_id:
                try:
                    target = self.env[rec.destination_model].browse(rec.destination_id).exists()
                    name = target.display_name if target else False
                except AccessError:
                    name = False
            rec.destination_name = name

    @api.depends('failure_code', 'state')
    def _compute_failure_guidance(self):
        guidance = {
            'duplicate': _('Open the existing message that uses this Message-ID, then ignore this email or route it manually.'),
            'attachment': _('Check the original attachments. Re-import the original .eml file if an attachment is damaged.'),
            'access': _('Choose a destination you can edit, or ask an administrator to adjust your access.'),
            'validation': _('Check the destination model, record and company, then retry.'),
        }
        for rec in self:
            rec.failure_guidance = guidance.get(rec.failure_code, False) if rec.state == 'failed' else False

    @api.depends('original_message_id', 'in_reply_to', 'references', 'thread_key', 'company_id')
    def _compute_conversation(self):
        for rec in self:
            refs = list(dict.fromkeys(re.findall(
                r'<[^<>\s]+@[^<>\s]+>', (rec.in_reply_to or '') + ' ' + (rec.references or ''))))[:30]
            parts = []
            if refs:
                parts.append(('original_message_id', 'in', refs))
            if rec.original_message_id:
                parts += [('in_reply_to', '=', rec.original_message_id),
                          ('references', 'ilike', rec.original_message_id)]
            if rec.thread_key:
                parts.append(('thread_key', '=', rec.thread_key))
            if not parts or not rec.id:
                rec.conversation_ids = False
                continue
            domain = [('id', '!=', rec.id), ('company_id', '=', rec.company_id.id)] + ['|'] * (len(parts) - 1) + parts
            rec.conversation_ids = self.search(domain, order='received_at, id', limit=20)

    @api.model
    def _capture(self, raw, reason, company, keep_raw=False, gateway=None,
                 fetchmail_server_id=0, fetchmail_server_name=False, raw_exact=False):
        vals, parts = parse_mime(raw)
        scope = str(company.id) if company else 'quarantine'
        key = vals['original_message_id'].strip() or hashlib.sha256(raw).hexdigest()
        fingerprint = hashlib.sha256(key.encode()).hexdigest()
        # Same mailbox scope and Message-ID may be delivered repeatedly.
        self.env.cr.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', [scope + ':' + fingerprint])
        Queue = self.sudo().with_context(mail_create_nolog=True, mail_create_nosubscribe=True, mail_notrack=True)
        existing = Queue.search([('scope_key', '=', scope), ('fingerprint', '=', fingerprint)], limit=1)
        if existing:
            return existing
        empty_parts = [name for name, mime, payload, content_id in parts if not payload]
        if empty_parts:
            vals['attachment_warning'] = _('%s attachment(s) were empty or unreadable in the original email.') % len(empty_parts)
        notes = {
            'unrouted': _('Odoo found no route for this email.'),
            'catchall': _('The email reached the catchall without a reply reference.'),
            'alias': _('An alias rejected this email before it was delivered.'),
            'loop': _('Odoo dropped this email because its headers indicate a mail loop.'),
            'processing': _('Odoo found a route, then failed while creating or updating the record.'),
            'manual': _('Imported from an original .eml file.'),
        }
        vals.update(company_id=company.id if company else False, fingerprint=fingerprint,
                    scope_key=scope, failure_category=reason, gateway=gateway,
                    failure_reason=notes.get(reason) or False,
                    fetchmail_server_id=fetchmail_server_id or 0,
                    fetchmail_server_name=fetchmail_server_name or False,
                    raw_is_original=bool(keep_raw and raw_exact),
                    raw_mime=base64.b64encode(raw) if keep_raw else False)
        if company and vals['sender']:
            emails = addresses(vals['sender'])
            if len(emails) == 1:
                partners = self.env['res.partner'].sudo().search([('email', '=ilike', next(iter(emails))), ('company_id', 'in', [False, company.id])], limit=2)
                if len(partners) == 1:
                    vals['author_id'] = partners.id
        item = Queue.create(vals)
        self.env['kz.lost.attachment'].sudo().create([
            {'message_id': item.id, 'name': name, 'mimetype': mime, 'content_id': content_id,
             'content': base64.b64encode(payload), 'checksum': hashlib.sha256(payload).hexdigest(),
             'size': len(payload)} for name, mime, payload, content_id in parts
        ])
        item._bind_inline_images()
        item._log('capture', 'Captured for review')
        return item

    def _bind_inline_images(self):
        """Point cid: images at the stored attachment so the safe body can show them."""
        self.ensure_one()
        body = self.body or ''
        if 'cid:' not in body.lower():
            return
        updated = body
        for part in self.attachment_ids:
            token = (part.content_id or '').strip().strip('<>')
            if not token:
                continue
            url = '/web/content/kz.lost.attachment/%s/content' % part.id
            updated = re.sub('(?i)cid:%s' % re.escape(token), lambda match: url, updated)
        if updated != body:
            self.sudo().write({'body': updated})

    def _log(self, operation, outcome, target=None, mode=None, actor=None, rule=None):
        self.ensure_one()
        self.env['kz.lost.history'].sudo().create({
            'message_id': self.id, 'company_id': self.company_id.id,
            'subject_snapshot': self.subject, 'operation': operation, 'outcome': outcome,
            'actor_id': actor or self.env.uid, 'destination_model': target._name if target else False,
            'destination_id': target.id if target else 0, 'mode': mode,
            'rule_name': rule.name if rule else False, 'rule_version': rule.version if rule else 0,
        })

    def message_post(self, **kwargs):
        # Only recovery managers may reply or forward from a lost email.
        self._require_manager()
        return super().message_post(**kwargs)

    def _require_manager(self):
        self.check_access('read')
        if not (self.env.su or self.env.user.has_group(PREFIX + 'group_manager')):
            raise AccessError(_('Recovery manager access is required.'))

    def _lock(self):
        self.ensure_one()
        self.env.cr.execute('SELECT id FROM kz_lost_message WHERE id=%s FOR UPDATE', [self.id])
        if not self.env.cr.fetchone():
            raise UserError(_('This email is no longer available.'))
        self.invalidate_recordset()
        # Recheck access after waiting for another transaction to assign the company.
        self.check_access('read')

    def _set_auto_status(self, status, detail):
        self.ensure_one()
        self._require_manager()
        changed = self.auto_status != status or self.auto_detail != detail
        self.sudo().write({'auto_status': status, 'auto_detail': detail})
        if changed and status in ('conflict', 'blocked'):
            self._log('automatic_review', detail, mode='automatic')

    def _check_target(self, target):
        self.ensure_one()
        if not self.company_id or self.company_id not in self.env.companies:
            raise DestinationDenied(_('Assign an enabled company before routing.'))
        config = self.env['kz.lost.settings']._for_company(self.company_id)
        if not config:
            raise ValidationError(_('Create the company recovery configuration first.'))
        if not target or not config._allows_model(target._name) or target._name not in dict(self.env['kz.lost.settings']._eligible_models()):
            raise ValidationError(_('Select an allowed business record with chatter.'))
        target = target.exists()
        if not target:
            raise ValidationError(_('The destination no longer exists.'))
        target.check_access('read')
        target.check_access('write')
        if target.company_id != self.company_id and not (not target.company_id and config.allow_shared_records):
            if not target.company_id:
                raise DestinationDenied(_('The destination has no company, so it is treated as a shared record. '
                                          'Set its company to match the email, or ask an administrator to enable '
                                          'Allow Shared Records in Company Settings.'))
            raise DestinationDenied(_('The destination belongs to a different company than the email.'))
        return target

    def _route(self, target, mode='manual', notify_partner_ids=None):
        self.ensure_one()
        self._require_manager()
        self._lock()
        if self.state not in ('pending', 'failed'):
            raise UserError(_('Only pending or failed emails may be routed.'))
        target = self._check_target(target)
        config = self.env['kz.lost.settings']._for_company(self.company_id)
        if self.attempts >= config.max_attempts:
            raise UserError(_('Retry limit reached. Ask an administrator to reset attempts.'))
        self.sudo().write({'state': 'processing', 'attempts': self.attempts + 1})
        try:
            with self.env.cr.savepoint():
                # Use an internal note so the native portal checks also cover direct reads.
                values = {'model': target._name, 'res_id': target.id, 'subject': self.subject,
                          'body': self.body, 'email_from': self.sender, 'author_id': False,
                          'date': self.sent_date or self.received_at, 'message_type': 'comment',
                          'subtype_id': self.env.ref('mail.mt_note').id, 'is_internal': True,
                          'record_company_id': self.company_id.id}
                # Avoid linking a recovered message to an unrelated thread by its supplied Message-ID.
                original_id = self.original_message_id
                if original_id and re.fullmatch(r'<[^<>\s]+@[^<>\s]+>', original_id):
                    self.env.cr.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', ['lost-route:' + original_id])
                    if self.env['mail.message'].sudo().search_count([('message_id', '=', original_id)], limit=1):
                        raise RecoveryFailure('duplicate', _('A native message already uses this Message-ID. Review it before recovery.'))
                    values['message_id'] = original_id
                message = self.env['mail.message'].create(values)
                # Bind files to the private message, not the portal-visible business record.
                files = self.env['ir.attachment']
                for part in self.attachment_ids:
                    payload = base64.b64decode(part.with_context(bin_size=False).content or b'')
                    if len(payload) != part.size or hashlib.sha256(payload).hexdigest() != part.checksum:
                        raise RecoveryFailure('attachment', _('An original attachment failed its integrity check.'))
                    attachment = files.create({'name': part.name, 'datas': base64.b64encode(payload),
                                               'mimetype': part.mimetype, 'res_model': 'mail.message',
                                               'res_id': message.id, 'company_id': self.company_id.id,
                                               'public': False})
                    if hashlib.sha256(base64.b64decode(attachment.with_context(bin_size=False).datas or b'')).hexdigest() != part.checksum:
                        raise RecoveryFailure('attachment', _('A copied attachment failed its integrity check.'))
                    files |= attachment
                if files:
                    message.write({'attachment_ids': [(6, 0, files.ids)]})
                now = fields.Datetime.now()
                self.sudo().write({'state': 'recovered', 'recovered_message_id': message.id,
                                   'destination_model': target._name, 'destination_id': target.id,
                                   'routed_at': now, 'routed_by': self.env.uid, 'route_mode': mode,
                                   'recovery_hours': (now - self.received_at).total_seconds() / 3600,
                                   'failure_reason': False, 'failure_code': False, 'next_retry_at': False,
                                   'route_subtype_id': self.env.ref('mail.mt_note').id,
                                   'auto_status': 'routed' if mode == 'automatic' else False,
                                   'auto_detail': False})
                self._log('route', 'Recovered; attachments verified', target, mode)
        except (AccessError, UserError, ValidationError, ValueError) as error:
            if isinstance(error, RecoveryFailure):
                code = error.code
                reason = {
                    'duplicate': _('A native message already uses this Message-ID. Review the existing message.'),
                    'attachment': _('Attachment integrity verification failed. Review the original attachment.'),
                }[code]
            elif isinstance(error, AccessError):
                code, reason = 'access', _('Recovery was denied by record or attachment permissions.')
            else:
                code, reason = 'validation', _('Recovery validation failed. Review the selected destination and email data.')
            permanent = code in ('duplicate', 'attachment')
            exhausted = self.attempts >= config.max_attempts
            delay = fields.Datetime.now() + timedelta(minutes=config.retry_delay_minutes)
            status = 'limit' if exhausted else ('blocked' if permanent else 'failed')
            self.sudo().write({'state': 'failed', 'failure_code': code, 'failure_reason': reason,
                               'next_retry_at': delay if not (permanent or exhausted) else False,
                               'auto_status': status, 'auto_detail': (
                                   _('Manual review is required before another automatic attempt.') if permanent else
                                   _('Retry limit reached.') if exhausted else _('Retry delay applies to automation.'))})
            self._log('route', _('Failed; no destination changes retained. %s') % reason, target, mode)
            self._discuss_result(False)
            return False
        self._notify_followers(target, notify_partner_ids)
        self._discuss_result(True)
        return True

    @api.model
    def _followers_for(self, target):
        # Internal followers who can read the destination; used for the optional routing notification.
        partners = self.env['res.partner']
        if not target or not hasattr(target, 'message_follower_ids'):
            return partners
        for partner in target.sudo().message_follower_ids.partner_id:
            user = partner.user_ids.filtered(lambda u: u.active and not u.share)[:1]
            if user and target.with_user(user).has_access('read'):
                partners |= partner
        return partners

    def _notify_followers(self, target, partner_ids):
        self.ensure_one()
        partners = self._followers_for(target).filtered(lambda p: p.id in (partner_ids or []))
        if not partners:
            return
        try:
            with self.env.cr.savepoint():
                target.sudo().message_notify(
                    partner_ids=partners.ids, subject=_('Lost email recovered'),
                    body=escape(_('A lost email was recovered into this record by %s.') % self.env.user.name),
                    author_id=self.env.user.partner_id.id)
        except (AccessError, UserError, ValidationError, ValueError):
            _logger.warning('Follower notification could not be sent for lost email %s', self.id)

    @api.model
    def _post_discuss(self, cfg, text):
        # Generic text only: no subject, sender, recipient, body or attachment data.
        channel = cfg.discuss_channel_id.sudo()
        if not channel:
            return False
        try:
            with self.env.cr.savepoint():
                channel.message_post(body=escape(text), author_id=self.env.ref('base.partner_root').id,
                                     message_type='comment', subtype_xmlid='mail.mt_comment')
        except (AccessError, UserError, ValidationError, ValueError):
            _logger.warning('Discuss notification could not be posted for company %s', cfg.company_id.id)
            return False
        return True

    def _discuss_result(self, success):
        self.ensure_one()
        cfg = self.env['kz.lost.settings']._for_company(self.company_id)
        if not (cfg and cfg.discuss_notify_result and cfg.discuss_channel_id):
            return
        mode = dict(self._fields['route_mode'].selection).get(self.route_mode, '')
        if success:
            text = _('A lost email was recovered by %(user)s (%(mode)s).', user=self.env.user.name, mode=mode)
        else:
            code = dict(self._fields['failure_code'].selection).get(self.failure_code, '')
            text = _('Recovery of a lost email failed: %(code)s. Open Lost Email Recovery to review.', code=code)
        self._post_discuss(cfg, text)

    def action_route(self):
        self._require_manager()
        return {'type': 'ir.actions.act_window', 'name': _('Route Lost Emails'), 'res_model': 'kz.lost.route.wizard',
                'view_mode': 'form', 'target': 'new', 'context': {'default_message_ids': [(6, 0, self.ids)]}}

    def action_manage(self):
        self._require_manager()
        return {'type': 'ir.actions.act_window', 'name': _('Manage Lost Emails'), 'res_model': 'kz.lost.manage.wizard',
                'view_mode': 'form', 'target': 'new', 'context': {'default_message_ids': [(6, 0, self.ids)]}}

    def action_open_document(self):
        self.ensure_one()
        self.check_access('read')
        if not self.destination_model or self.destination_model not in self.env:
            raise UserError(_('No related document is available.'))
        target = self.env[self.destination_model].browse(self.destination_id).exists()
        if not target:
            raise UserError(_('The related document no longer exists.'))
        target.check_access('read')
        return {'type': 'ir.actions.act_window', 'name': _('Related Document'), 'res_model': target._name,
                'res_id': target.id, 'view_mode': 'form', 'target': 'current'}

    def _reference_tokens(self, text):
        sample = (text or '')[:20000]
        strict = set(re.findall(r'\b[A-Za-z]{1,12}[-/]?\d{2,}(?:[/\-]\d+)*\b', sample))
        rich = {token for token in re.findall(r'\b[A-Za-z0-9][A-Za-z0-9._/\-]{4,40}\b', sample) if any(ch.isdigit() for ch in token)}
        rich.update(re.findall(
            r'(?:ticket|helpdesk|case|invoice|order|ref(?:erence)?|payment)\s*[#:]?\s*([A-Za-z0-9][A-Za-z0-9./_\-]{2,40})',
            sample, flags=re.I))
        rich.update(re.findall(r'#([A-Za-z0-9][A-Za-z0-9./_\-]{2,40})', sample))
        subject = ' '.join((self.subject or '').split())
        if 4 <= len(subject) <= 80 and any(ch.isdigit() for ch in subject):
            rich.add(subject)
            rich.add(re.sub(r'\s+', '', subject))
        numbers = {int(token) for token in rich | strict if token.isdigit() and 3 <= len(token) <= 12}
        return strict, rich, numbers

    def _match_references(self, names, text, consider):
        """Match sale, purchase, invoice and helpdesk references, then other document names."""
        strict, rich, numbers = self._reference_tokens(text)
        # field -> which token set to use. Helpdesk titles stay on the strict set; ticket numbers do not.
        specific = {
            'sale.order': (('name', 'strict'), ('client_order_ref', 'rich')),
            'purchase.order': (('name', 'strict'), ('partner_ref', 'rich')),
            'account.move': (('name', 'strict'), ('payment_reference', 'rich'), ('ref', 'rich'), ('invoice_origin', 'strict')),
            'helpdesk.ticket': (('ticket_ref', 'rich'), ('number', 'number'), ('name', 'strict')),
        }
        for model_name in names:
            model = self.env[model_name]
            plan = specific.get(model_name)
            if plan is None:
                if 'name' in model._fields and model._fields['name'].type == 'char' and strict:
                    plan = (('name', 'strict'),)
                else:
                    continue
            company_domain = [('company_id', '=', self.company_id.id)] if 'company_id' in model._fields else []
            for fname, kind in plan:
                if fname not in model._fields:
                    continue
                field = model._fields[fname]
                if kind == 'number':
                    if field.type != 'integer' or not numbers:
                        continue
                    domain = company_domain + [(fname, 'in', sorted(numbers)[:30])]
                elif field.type == 'char':
                    tokens = strict if kind == 'strict' else rich | strict
                    if not tokens:
                        continue
                    domain = company_domain + [(fname, 'in', sorted(tokens, key=len, reverse=True)[:40])]
                else:
                    continue
                try:
                    for target in model.search(domain, limit=3):
                        consider(target, 'reference')
                except (AccessError, UserError, ValidationError):
                    continue

    def _suggest(self):
        """Return (record, explanation, evidence level) for one email; level is high, medium, low or none."""
        self.ensure_one()
        self._require_manager()
        empty = self.env['ir.model'].browse()
        if not self.company_id:
            return empty, _('Assign a company first.'), 'none'
        config = self.env['kz.lost.settings']._for_company(self.company_id)
        if not config:
            return empty, _('Create the company recovery configuration first.'), 'none'
        eligible = set(dict(self.env['kz.lost.settings']._eligible_models()))
        names = [name for name in eligible if config._allows_model(name)]
        candidates = {}

        def consider(target, source):
            try:
                target = self._check_target(target)
            except (AccessError, UserError, ValidationError):
                return
            candidates.setdefault((target._name, target.id), (target, set()))[1].add(source)

        # Reply headers are only a hint, never permission or automatic routing authority.
        thread_ids = list(dict.fromkeys(re.findall(
            r'<[^<>\s]+@[^<>\s]+>', (self.in_reply_to or '') + ' ' + (self.references or ''))))[:30]
        if thread_ids and names:
            try:
                native = self.env['mail.message'].search([
                    ('message_id', 'in', thread_ids), ('model', 'in', names),
                    ('record_company_id', '=', self.company_id.id)], limit=30)
                for message in native:
                    if message.res_id:
                        consider(self.env[message.model].browse(message.res_id), 'thread')
            except (AccessError, UserError, ValidationError):
                pass

        # Conversation continuity: earlier lost emails of the same thread (including Outlook Thread-Index)
        # that were already recovered point to the same record.
        parts = []
        if thread_ids:
            parts.append(('original_message_id', 'in', thread_ids))
        if self.thread_key:
            parts.append(('thread_key', '=', self.thread_key))
        if parts and names:
            domain = [('company_id', '=', self.company_id.id), ('state', '=', 'recovered'),
                      ('id', '!=', self.id)] + ['|'] * (len(parts) - 1) + parts
            for previous in self.search(domain, limit=10):
                if previous.destination_model in names and previous.destination_id:
                    consider(self.env[previous.destination_model].browse(previous.destination_id).exists(), 'thread')

        visible = ''
        try:
            visible = html.fragment_fromstring(self.body or '', create_parent='div').text_content()
        except (html.etree.ParserError, ValueError, TypeError):
            visible = ''
        self._match_references(names, '%s\n%s\n%s' % (self.subject or '', self.body_plain or '', visible), consider)

        if len(candidates) == 1:
            target, evidence = next(iter(candidates.values()))
            if evidence == {'thread', 'reference'}:
                return target, _('Reply thread and document reference agree. Confirm the destination.'), 'high'
            if 'thread' in evidence:
                return target, _('An accessible reply-thread record matches. Verify the destination.'), 'medium'
            label = self.env['ir.model'].sudo()._get(target._name).name or target._name
            return target, _('Exact match on %(document)s. Confirm the destination.', document=label), 'medium'
        if candidates:
            return empty, _('Multiple possible records; review manually.'), 'none'

        # A unique exact sender match is a weaker, manual-only Contact suggestion.
        sender_addresses = addresses(self.sender)
        if 'res.partner' in names and len(sender_addresses) == 1:
            try:
                companies = [self.company_id.id, False] if config.allow_shared_records else [self.company_id.id]
                partners = self.env['res.partner'].search([
                    ('email', '=ilike', next(iter(sender_addresses))),
                    ('company_id', 'in', companies)], limit=2)
                if len(partners) == 1:
                    consider(partners, 'sender')
                    if len(candidates) == 1:
                        return partners, _('Unique sender email match only. Verify identity and destination manually.'), 'low'
            except (AccessError, UserError, ValidationError):
                pass
        return empty, _('No exact accessible destination found.'), 'none'

    def _extract_lead_values(self):
        """Values for a new lead or contact, taken from one email; the user confirms them in the wizard."""
        self.ensure_one()
        self._require_manager()
        name, email = parseaddr(self.sender or '')
        text = html.fragment_fromstring(self.body or '', create_parent='div').text_content()
        phone = re.search(r'(?<![\w+])(\+?\d[\d\s().-]{6,18}\d)(?!\w)', text[:5000])
        partner = self.env['res.partner']
        if email and self.company_id:
            found = self.env['res.partner'].search([
                ('email', '=ilike', email), ('company_id', 'in', [False, self.company_id.id])], limit=2)
            partner = found if len(found) == 1 else partner
        return {'name': self.subject, 'contact_name': name or partner.name or '', 'contact_email': email or '',
                'contact_phone': phone.group(1).strip() if phone else '', 'contact_partner_id': partner.id}

    def _quoted_body(self):
        header = escape(_('On %(date)s, %(sender)s wrote:', date=self.sent_date or self.received_at, sender=self.sender or ''))
        return Markup('<p><br/></p><p>%s</p><blockquote>%s</blockquote>') % (header, Markup(self.body or ''))

    def _known_partners(self, address_text):
        own = {addr for addr in (self.env['res.company'].sudo().search([]).mapped('email')) if addr}
        wanted = {a for a in addresses(address_text) if a not in {o.lower() for o in own}}
        partners = self.env['res.partner']
        for address in sorted(wanted)[:20]:
            found = self.env['res.partner'].search([('email', '=ilike', address)], limit=2)
            if len(found) == 1:
                partners |= found
        return partners

    def _draft_addresses(self, address_text):
        own = {addr.lower() for addr in self.env['res.company'].sudo().search([]).mapped('email') if addr}
        found = []
        seen = set()
        for _name, addr in getaddresses([address_text or '']):
            key = addr.strip().lower()
            if '@' not in addr or key in own or key in seen:
                continue
            seen.add(key)
            found.append(addr.strip())
            if len(found) >= 50:
                break
        return ', '.join(found)

    def action_reply(self):
        return self.env['kz.lost.draft']._open_composer(self, 'reply')

    def action_reply_all(self):
        return self.env['kz.lost.draft']._open_composer(self, 'reply_all')

    def action_forward(self):
        return self.env['kz.lost.draft']._open_composer(self, 'forward')

    def action_view_drafts(self):
        self.ensure_one()
        self._require_manager()
        return {'type': 'ir.actions.act_window', 'name': _('Email Drafts'), 'res_model': 'kz.lost.draft',
                'view_mode': 'list,form', 'domain': [('message_id', '=', self.id)],
                'context': {'default_message_id': self.id}}


class LostAttachment(models.Model):
    _name = 'kz.lost.attachment'
    _description = 'Original Email Attachment'

    message_id = fields.Many2one('kz.lost.message', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='message_id.company_id', store=True, index=True)
    name = fields.Char(required=True, readonly=True)
    mimetype = fields.Char(readonly=True)
    content_id = fields.Char(string='Content ID', readonly=True)
    content = fields.Binary(attachment=False, readonly=True)
    checksum = fields.Char(readonly=True)
    size = fields.Integer(readonly=True)
    preview_html = fields.Html(string='Preview', compute='_compute_preview_html', sanitize=False)

    def _compute_preview_html(self):
        limit = 2 * 1024 * 1024
        for part in self:
            mime = (part.mimetype or '').lower()
            if part.size and part.size > limit:
                part.preview_html = _('<p>This file is too large to preview here. Download it below.</p>')
                continue
            payload = base64.b64decode(part.with_context(bin_size=False).content or b'')
            if mime.startswith('image/') and mime not in ('image/svg+xml', 'image/svg'):
                encoded = base64.b64encode(payload).decode()
                part.preview_html = Markup('<img src="data:%s;base64,%s" alt="%s" style="max-width:100%%"/>') % (
                    escape(mime), encoded, escape(part.name or ''))
            elif mime in ('text/plain', 'text/csv', 'text/xml', 'application/xml', 'application/json', 'text/html'):
                text = payload[:100000].decode('utf-8', errors='replace')
                part.preview_html = Markup('<pre style="white-space:pre-wrap">%s</pre>') % escape(text)
            elif mime == 'application/pdf' and len(payload) <= limit:
                encoded = base64.b64encode(payload).decode()
                part.preview_html = Markup('<embed type="application/pdf" src="data:application/pdf;base64,%s" width="100%%" height="480"/>') % encoded
            else:
                part.preview_html = _('<p>Download the file to open it.</p>')


class LostHistory(models.Model):
    _name = 'kz.lost.history'
    _description = 'Email Recovery History'
    _order = 'create_date desc, id desc'
    _rec_name = 'subject_snapshot'

    message_id = fields.Many2one('kz.lost.message', ondelete='set null', index=True)
    company_id = fields.Many2one('res.company', ondelete='restrict', index=True)
    subject_snapshot = fields.Char(readonly=True)
    operation = fields.Char(readonly=True)
    outcome = fields.Char(readonly=True)
    actor_id = fields.Many2one('res.users', readonly=True)
    destination_model = fields.Char(readonly=True)
    destination_id = fields.Integer(readonly=True)
    mode = fields.Char(readonly=True)
    rule_name = fields.Char(readonly=True)
    rule_version = fields.Integer(readonly=True)
