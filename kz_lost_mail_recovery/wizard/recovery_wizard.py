import base64
from datetime import timedelta

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError
from ..models.lost_message import DestinationDenied
from ..models.settings import PREFIX, is_destination


def notification(message, warning=False):
    return {'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'title': _('Lost Email Recovery'), 'message': message,
                       'type': 'warning' if warning else 'success', 'sticky': True,
                       'next': {'type': 'ir.actions.act_window_close'}}}


class LostRouteWizard(models.TransientModel):
    _name = 'kz.lost.route.wizard'
    _description = 'Route Lost Emails'

    message_ids = fields.Many2many('kz.lost.message', required=True, readonly=True)
    allowed_choice_ids = fields.Many2many('kz.lost.destination.choice', compute='_compute_allowed_choices')
    destination_model_id = fields.Many2one('kz.lost.destination.choice', string='Destination Model', ondelete='set null')
    destination_model = fields.Char(related='destination_model_id.model', readonly=True)
    destination_res_id = fields.Many2oneReference(string='Destination Record', model_field='destination_model')
    suggestion = fields.Char(readonly=True)
    confidence = fields.Selection([('high', 'High Evidence'), ('medium', 'Medium Evidence'), ('low', 'Low Evidence')],
                                  string='Evidence Level', readonly=True,
                                  help='How much independent evidence supports the suggestion. It is never an authorization.')
    # Preview of the email before it is routed (single email only).
    preview_subject = fields.Char(compute='_compute_preview')
    preview_sender = fields.Char(compute='_compute_preview')
    preview_body = fields.Html(compute='_compute_preview', sanitize=False)
    preview_attachment_ids = fields.Many2many('kz.lost.attachment', compute='_compute_preview')
    single_message = fields.Boolean(compute='_compute_preview')
    # Optional follower notification.
    notify_followers = fields.Boolean(string='Notify Followers',
                                      help='Send a short internal notification, without the email content, to selected followers.')
    allowed_follower_ids = fields.Many2many('res.partner', compute='_compute_allowed_followers')
    follower_partner_ids = fields.Many2many('res.partner', 'kz_lost_route_wizard_partner_rel', 'wizard_id', 'partner_id',
                                            string='Followers to Notify')
    # Optional creation of a new business record from one email.
    create_record = fields.Boolean(string='Create a New Record')
    create_model = fields.Selection(selection='_selection_create_model', string='New Record Type')
    lead_name = fields.Char(string='Title')
    contact_name = fields.Char()
    contact_email = fields.Char()
    contact_phone = fields.Char()
    contact_partner_id = fields.Many2one('res.partner', string='Customer / Vendor')
    team_choice = fields.Selection(selection='_selection_team', string='Helpdesk Team')
    project_choice = fields.Selection(selection='_selection_project', string='Project')

    @api.depends('message_ids')
    def _compute_allowed_choices(self):
        # Loaded as record data each time the wizard opens, so it never goes stale in the browser.
        names = [name for name, label in self.env['kz.lost.settings']._eligible_models()]
        model_ids = self.env['ir.model'].sudo().search([('model', 'in', names)]).ids
        choices = self.env['kz.lost.destination.choice'].search([('id', 'in', model_ids)])
        for wizard in self:
            wizard.allowed_choice_ids = choices

    @api.depends('message_ids')
    def _compute_preview(self):
        for wizard in self:
            item = wizard.message_ids[:1]
            wizard.single_message = len(wizard.message_ids) == 1
            if wizard.single_message:
                wizard.preview_subject = item.subject
                wizard.preview_sender = item.sender
                wizard.preview_body = item.body
                wizard.preview_attachment_ids = item.attachment_ids
            else:
                wizard.preview_subject = _('%s emails selected', len(wizard.message_ids))
                wizard.preview_sender = False
                wizard.preview_body = False
                wizard.preview_attachment_ids = False

    @api.depends('destination_model', 'destination_res_id')
    def _compute_allowed_followers(self):
        eligible = dict(self.env['kz.lost.settings']._eligible_models())
        for wizard in self:
            partners = self.env['res.partner']
            if wizard.destination_model in eligible and wizard.destination_res_id:
                target = self.env[wizard.destination_model].browse(wizard.destination_res_id).exists()
                if target and target.has_access('read'):
                    partners = self.env['kz.lost.message']._followers_for(target)
            wizard.allowed_follower_ids = partners

    @api.onchange('destination_model_id')
    def _onchange_destination_model_id(self):
        self.destination_res_id = False
        self.follower_partner_ids = False

    @api.model
    def _selection_create_model(self):
        labels = (
            ('res.partner', _('Contact')),
            ('crm.lead', _('CRM Lead')),
            ('sale.order', _('Sales Order')),
            ('purchase.order', _('Purchase Order')),
            ('account.move', _('Customer Invoice')),
            ('helpdesk.ticket', _('Helpdesk Ticket')),
            ('project.task', _('Task')),
        )
        choices = []
        for model_name, label in labels:
            if model_name not in self.env:
                continue
            model = self.env[model_name]
            if is_destination(model) and model.has_access('create'):
                choices.append((model_name, label))
        return choices

    @api.model
    def _selection_team(self):
        if 'helpdesk.team' not in self.env:
            return []
        try:
            domain = [('company_id', 'in', self.env.companies.ids + [False])] if 'company_id' in self.env['helpdesk.team']._fields else []
            teams = self.env['helpdesk.team'].search(domain, limit=100)
        except AccessError:
            return []
        return [(str(team.id), team.display_name) for team in teams]

    @api.model
    def _selection_project(self):
        if 'project.project' not in self.env:
            return []
        try:
            domain = [('company_id', 'in', self.env.companies.ids + [False])] if 'company_id' in self.env['project.project']._fields else []
            projects = self.env['project.project'].search(domain, limit=100)
        except AccessError:
            return []
        return [(str(project.id), project.display_name) for project in projects]

    @api.onchange('create_record')
    def _onchange_create_record(self):
        if self.create_record:
            self.destination_model_id = False
            self.destination_res_id = False
            self.follower_partner_ids = False
            self.notify_followers = False

    def _destination(self):
        self.ensure_one()
        model = self.destination_model
        if not model or not self.destination_res_id:
            raise UserError(_('Choose a destination model and record.'))
        if model not in dict(self.env['kz.lost.settings']._eligible_models()):
            raise UserError(_('This destination model is not enabled in the company configuration.'))
        record = self.env[model].browse(self.destination_res_id).exists()
        if not record:
            raise UserError(_('The selected destination record no longer exists.'))
        return record

    def _reopen(self):
        return {'type': 'ir.actions.act_window', 'name': _('Route Lost Emails'), 'res_model': self._name,
                'res_id': self.id, 'view_mode': 'form', 'target': 'new'}

    def action_suggest(self):
        self.ensure_one()
        self.check_access('write')
        self.message_ids._require_manager()
        if len(self.message_ids) != 1:
            raise UserError(_('Suggestions are available for one message at a time.'))
        target, reason, level = self.message_ids._suggest()
        choice = self.env['kz.lost.destination.choice'].search([('model', '=', target._name)], limit=1) if target else False
        self.write({'suggestion': reason, 'confidence': level if choice and level != 'none' else False,
                    'destination_model_id': choice.id if choice else False,
                    'destination_res_id': target.id if choice else 0})
        return self._reopen()

    def action_extract(self):
        self.ensure_one()
        self.check_access('write')
        self.message_ids._require_manager()
        if len(self.message_ids) != 1:
            raise UserError(_('Extraction is available for one email at a time.'))
        values = self.message_ids._extract_lead_values()
        self.write({'lead_name': values['name'], 'contact_name': values['contact_name'],
                    'contact_email': values['contact_email'], 'contact_phone': values['contact_phone'],
                    'contact_partner_id': values['contact_partner_id']})
        return self._reopen()

    def _partner_for_new(self, item, required):
        if self.contact_partner_id:
            partner = self.contact_partner_id.exists()
            if not partner:
                raise UserError(_('The selected contact no longer exists.'))
            partner.check_access('read')
            return partner
        if not (self.contact_name or self.contact_email):
            if required:
                raise UserError(_('Choose a contact or enter a name or email.'))
            return self.env['res.partner']
        return self.env['res.partner'].create({
            'name': self.contact_name or self.contact_email,
            'email': self.contact_email,
            'phone': self.contact_phone,
            'company_id': item.company_id.id,
        })

    def _company_values(self, model, company):
        field = model._fields.get('company_id')
        if field and not field.related and not field.compute:
            return {'company_id': company.id}
        return {}

    def _put(self, vals, model, field_name, value):
        if value and field_name in model._fields:
            vals[field_name] = value

    def _new_record(self, item):
        """Create the document the person confirmed. A failed route rolls this back."""
        self.ensure_one()
        if len(self.message_ids) != 1 or not item.company_id or item.company_id not in self.env.companies:
            raise UserError(_('Record creation requires one email and an enabled company.'))
        model_name = self.create_model
        allowed = dict(self._selection_create_model())
        if model_name not in allowed or model_name not in self.env:
            raise UserError(_('Choose a record type that you can create.'))
        model = self.env[model_name]
        if not model.has_access('create') or not is_destination(model):
            raise AccessError(_('You cannot create this document.'))
        cfg = self.env['kz.lost.settings']._for_company(item.company_id)
        if not cfg or not cfg._allows_model(model_name):
            raise AccessError(_('This destination is not allowed for the company.'))
        title = self.lead_name or item.subject or _('Lost email')
        if model_name == 'res.partner':
            if self.contact_partner_id:
                return self.contact_partner_id
            return self._partner_for_new(item, required=True)
        needs_partner = model_name in ('sale.order', 'purchase.order', 'account.move')
        partner = self._partner_for_new(item, required=needs_partner)
        vals = self._company_values(model, item.company_id)
        if model_name == 'crm.lead':
            vals.update({
                'name': title, 'contact_name': self.contact_name, 'email_from': self.contact_email,
                'phone': self.contact_phone, 'description': item.body,
            })
            if partner:
                vals['partner_id'] = partner.id
            return model.create(vals)
        if model_name == 'helpdesk.ticket':
            vals['name'] = title
            if partner:
                vals['partner_id'] = partner.id
            self._put(vals, model, 'partner_email', self.contact_email)
            self._put(vals, model, 'partner_phone', self.contact_phone)
            self._put(vals, model, 'description', item.body)
            team_field = model._fields.get('team_id')
            if self.team_choice:
                team = self.env['helpdesk.team'].browse(int(self.team_choice)).exists()
                if not team:
                    raise UserError(_('The helpdesk team no longer exists.'))
                team.check_access('read')
                vals['team_id'] = team.id
            elif team_field and team_field.required:
                raise UserError(_('Select a helpdesk team.'))
            return model.create(vals)
        if model_name == 'project.task':
            if not self.project_choice:
                raise UserError(_('Select a project.'))
            project = self.env['project.project'].browse(int(self.project_choice)).exists()
            if not project:
                raise UserError(_('The project no longer exists.'))
            project.check_access('read')
            vals.update({'name': title, 'project_id': project.id})
            if partner and 'partner_id' in model._fields:
                vals['partner_id'] = partner.id
            self._put(vals, model, 'description', item.body)
            return model.create(vals)
        vals['partner_id'] = partner.id
        self._put(vals, model, 'origin', _('Lost email'))
        if model_name == 'sale.order':
            self._put(vals, model, 'client_order_ref', title[:200])
            self._put(vals, model, 'note', item.body)
        elif model_name == 'purchase.order':
            self._put(vals, model, 'partner_ref', title[:200])
            self._put(vals, model, 'notes', item.body)
            self._put(vals, model, 'note', item.body)
        elif model_name == 'account.move':
            vals['move_type'] = 'out_invoice'
            self._put(vals, model, 'ref', title[:200])
            self._put(vals, model, 'invoice_origin', _('Lost email'))
            self._put(vals, model, 'narration', item.body)
        return model.create(vals)

    def action_confirm(self):
        self.ensure_one()
        self.check_access('write')
        self.message_ids._require_manager()
        if not self.message_ids or len(self.message_ids) > 50:
            raise UserError(_('Select between 1 and 50 emails.'))
        creating = bool(self.create_record)
        destination = False if creating else self._destination()
        notify = self.follower_partner_ids.ids if self.notify_followers and not creating else []
        success = 0
        failures = []
        for item in self.message_ids.sorted('id'):
            try:
                with self.env.cr.savepoint():
                    target = self._new_record(item) if creating else destination
                    ok = item._route(target, 'bulk' if len(self.message_ids) > 1 else 'manual', notify)
                    if not ok and creating:
                        # A failed route must not leave an empty business record.
                        raise UserError(_('Recovery failed.'))
                    if ok:
                        success += 1
                    else:
                        failures.append('%s: %s' % ((item.subject or '')[:60], item.failure_reason or _('Recovery failed.')))
            except DestinationDenied as error:
                failures.append('%s: %s' % ((item.subject or '')[:60], error.args[0]))
            except AccessError:
                failures.append('%s: %s' % ((item.subject or '')[:60],
                                            _('Odoo permissions deny access to the destination record.')))
            except (UserError, ValidationError) as error:
                failures.append('%s: %s' % ((item.subject or '')[:60],
                                            error.args[0] if error.args else _('Recovery validation failed.')))
        summary = _('%(ok)s recovered, %(bad)s failed.', ok=success, bad=len(failures))
        if failures:
            summary += _(' Review: %s') % '; '.join(failures)
        return notification(summary, bool(failures))


class LostManageWizard(models.TransientModel):
    _name = 'kz.lost.manage.wizard'
    _description = 'Manage Lost Emails'

    message_ids = fields.Many2many('kz.lost.message', required=True, readonly=True)
    operation = fields.Selection(selection='_selection_operations', required=True, default='ignore')
    reason = fields.Char()
    owner_id = fields.Many2one('res.users', domain=[('share', '=', False)])
    company_id = fields.Many2one('res.company')

    @api.model
    def _selection_operations(self):
        options = [('ignore', 'Ignore'), ('restore', 'Restore to Pending'), ('assign', 'Assign Owner'),
                   ('delete', 'Delete')]
        if self.env.su or self.env.user.has_group(PREFIX + 'group_admin'):
            options += [('company', 'Assign Quarantined Company'), ('reset', 'Reset Attempts'), ('purge', 'Purge Expired Email')]
        return options

    def action_confirm(self):
        self.ensure_one()
        self.check_access('write')
        self.message_ids._require_manager()
        if self.operation in ('company', 'reset', 'purge'):
            self.env['kz.lost.settings']._check_admin()
        if not self.message_ids or len(self.message_ids) > 50:
            raise UserError(_('Select between 1 and 50 emails.'))
        is_admin = self.env.su or self.env.user.has_group(PREFIX + 'group_admin')
        for item in self.message_ids.sorted('id'):
            item._lock()
            vals = {}
            if self.operation == 'ignore':
                if item.state not in ('pending', 'failed') or not (self.reason or '').strip():
                    raise UserError(_('Only unresolved emails can be ignored; enter a reason.'))
                vals = {'state': 'ignored', 'failure_reason': self.reason, 'failure_code': False,
                        'auto_status': False, 'auto_detail': False, 'next_retry_at': False}
            elif self.operation == 'restore':
                if item.state != 'ignored':
                    raise UserError(_('Only ignored emails can be restored.'))
                vals = {'state': 'pending', 'failure_reason': False, 'failure_code': False,
                        'last_auto_check': False, 'auto_status': False, 'auto_detail': False, 'next_retry_at': False}
            elif self.operation == 'assign':
                if self.owner_id and (self.owner_id.share or not self.owner_id.active or item.company_id not in self.owner_id.company_ids or not self.owner_id.has_group(PREFIX + 'group_user')):
                    raise AccessError(_('Choose an authorized internal recovery user in this company.'))
                vals = {'owner_id': self.owner_id.id}
            elif self.operation == 'delete':
                if item.state == 'recovered' and not is_admin:
                    raise UserError(_('Only administrators can delete recovered emails.'))
                if item.state == 'processing':
                    raise UserError(_('An email that is being processed cannot be deleted.'))
                item._log('delete', _('Deleted by user request; any recovered chatter note is retained'))
                item.sudo().unlink()
                continue
            elif self.operation == 'company':
                if item.company_id or item.state not in ('pending', 'failed') or self.company_id not in self.env.companies:
                    raise UserError(_('Only unresolved quarantined messages may be assigned to an enabled company.'))
                scope = str(self.company_id.id)
                self.env.cr.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', [scope + ':' + item.fingerprint])
                if item.sudo().search_count([('scope_key', '=', scope), ('fingerprint', '=', item.fingerprint), ('id', '!=', item.id)], limit=1):
                    raise UserError(_('A copy already exists in this company. Review both messages before assigning.'))
                # Scope the earlier quarantine history to the now-resolved company.
                # The assignment event remains in the audit trail.
                item.history_ids.sudo().filtered(lambda h: not h.company_id).write({'company_id': self.company_id.id})
                vals = {'company_id': self.company_id.id, 'scope_key': scope, 'last_auto_check': False,
                        'auto_status': False, 'auto_detail': False}
            elif self.operation == 'reset':
                if item.state not in ('pending', 'failed'):
                    raise UserError(_('Only unresolved emails can have attempts reset.'))
                vals = {'attempts': 0, 'state': 'pending', 'failure_reason': False, 'failure_code': False,
                        'last_auto_check': False, 'auto_status': False, 'auto_detail': False, 'next_retry_at': False}
            elif self.operation == 'purge':
                config = self.env['kz.lost.settings']._for_company(item.company_id)
                if not config or item.state not in ('ignored', 'recovered') or item.received_at > fields.Datetime.now() - timedelta(days=config.retention_days):
                    raise UserError(_('Only resolved emails past the retention period may be purged.'))
                item._log('purge', 'Original queue data removed; business chatter retained')
                item.sudo().unlink()
                continue
            item.sudo().write(vals)
            item._log(self.operation, 'Completed' + (': ' + self.reason if self.reason else ''))
        return notification(_('Selected emails updated.'))


class LostRerouteWizard(models.TransientModel):
    """Move an ordinary message that is attached to the wrong record onto the right one."""
    _name = 'kz.lost.reroute.wizard'
    _description = 'Reroute an Existing Message'

    mail_message_id = fields.Many2one('mail.message', string='Message', required=True,
                                      domain=[('model', '!=', False), ('res_id', '!=', 0),
                                              ('message_type', 'in', ['comment', 'email'])])
    source_summary = fields.Char(string='Currently Attached To', compute='_compute_source_summary')
    allowed_choice_ids = fields.Many2many('kz.lost.destination.choice', compute='_compute_allowed_choices')
    destination_model_id = fields.Many2one('kz.lost.destination.choice', string='New Destination Model', ondelete='set null')
    destination_model = fields.Char(related='destination_model_id.model', readonly=True)
    destination_res_id = fields.Many2oneReference(string='New Destination Record', model_field='destination_model')
    reviewed = fields.Boolean(string='I reviewed the source and destination')

    @api.depends('mail_message_id')
    def _compute_allowed_choices(self):
        names = [name for name, label in self.env['kz.lost.settings']._eligible_models()]
        model_ids = self.env['ir.model'].sudo().search([('model', 'in', names)]).ids
        choices = self.env['kz.lost.destination.choice'].search([('id', 'in', model_ids)])
        for wizard in self:
            wizard.allowed_choice_ids = choices

    @api.depends('mail_message_id')
    def _compute_source_summary(self):
        # Only the model and record name are shown, never the body of the earlier thread.
        for wizard in self:
            message = wizard.mail_message_id
            summary = False
            if message and message.model in self.env and message.res_id:
                try:
                    record = self.env[message.model].browse(message.res_id).exists()
                    summary = '%s: %s' % (self.env['ir.model']._get(message.model).name, record.display_name) if record else False
                except AccessError:
                    summary = _('A record you cannot read')
            wizard.source_summary = summary

    @api.onchange('destination_model_id')
    def _onchange_destination_model_id(self):
        self.destination_res_id = False

    def action_reroute(self):
        self.ensure_one()
        self.check_access('write')
        Settings = self.env['kz.lost.settings']
        Settings._check_admin()
        if not self.reviewed:
            raise UserError(_('Confirm that you reviewed the source and destination.'))
        message = self.mail_message_id.exists()
        old_model, old_res_id = message.model, message.res_id
        if (not message or not old_model or old_model not in self.env or message.message_type not in ('comment', 'email')
                or old_model.startswith(('kz.lost.', 'discuss.', 'mail.'))):
            raise UserError(_('Only ordinary messages attached to business records can be rerouted.'))
        self.env.cr.execute('SELECT id FROM mail_message WHERE id=%s FOR UPDATE', [message.id])
        source = self.env[old_model].browse(old_res_id).exists()
        if not source:
            raise UserError(_('The record this message is attached to no longer exists.'))
        source.check_access('write')
        model = self.destination_model
        if not model or not self.destination_res_id or model not in dict(Settings._eligible_models()):
            raise UserError(_('Choose an enabled destination model and record.'))
        target = self.env[model].browse(self.destination_res_id).exists()
        if not target:
            raise UserError(_('The selected destination record no longer exists.'))
        target.check_access('write')
        if target == source:
            raise UserError(_('The message is already attached to this record.'))
        company = target.company_id
        if not company or company not in self.env.companies:
            raise AccessError(_('The destination must belong to an enabled company.'))
        if 'company_id' in source._fields and source.company_id and source.company_id != company:
            raise DestinationDenied(_('Messages cannot be moved between companies.'))
        config = Settings._for_company(company)
        if not config or not config._allows_model(model):
            raise ValidationError(_('This destination model is not allowed for the company.'))
        message_sudo = message.sudo()
        # The same message record moves, so its identity, author, date and Message-ID are preserved.
        files = message_sudo.attachment_ids.filtered(lambda a: a.res_model == old_model and a.res_id == old_res_id)
        vals = {'model': model, 'res_id': target.id, 'record_company_id': company.id}
        parent = message_sudo.parent_id
        if parent and (parent.model, parent.res_id) != (model, target.id):
            vals['parent_id'] = False
        message_sudo.write(vals)
        files.write({'res_model': model, 'res_id': target.id})
        self.env['kz.lost.history'].sudo().create({
            'company_id': company.id, 'subject_snapshot': message.subject or message.record_name or _('(No subject)'),
            'operation': 'reroute', 'outcome': _('Message moved from %(old)s to %(new)s',
                                                  old='%s,%s' % (old_model, old_res_id), new='%s,%s' % (model, target.id)),
            'actor_id': self.env.uid, 'destination_model': model, 'destination_id': target.id, 'mode': 'manual'})
        return {'type': 'ir.actions.act_window', 'name': _('Related Document'), 'res_model': model,
                'res_id': target.id, 'view_mode': 'form', 'target': 'current'}


class LostImportWizard(models.TransientModel):
    _name = 'kz.lost.import.wizard'
    _description = 'Import Original Email'

    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    file = fields.Binary(required=True, attachment=False)
    filename = fields.Char()

    def action_import(self):
        self.ensure_one()
        self.check_access('write')
        self.env['kz.lost.settings']._check_admin()
        if self.company_id not in self.env.companies:
            raise AccessError(_('Select an enabled company.'))
        if not self.file or not (self.filename or '').lower().endswith('.eml'):
            raise ValidationError(_('Upload an original .eml file.'))
        config = self.env['kz.lost.settings']._for_company(self.company_id)
        if not config:
            raise UserError(_('Create the company recovery configuration first.'))
        item = self.env['kz.lost.message']._capture(base64.b64decode(self.with_context(bin_size=False).file), 'manual', self.company_id, config.keep_raw, 'Manual .eml import')
        return {'type': 'ir.actions.act_window', 'name': _('Lost Email'), 'res_model': item._name,
                'res_id': item.id, 'view_mode': 'form', 'target': 'current'}
