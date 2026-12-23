import logging
from datetime import timedelta

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import SQL
from .settings import addresses

_STAT_FIELDS = ('match_count', 'skip_count', 'conflict_count', 'success_count')

_logger = logging.getLogger(__name__)


class RoutingRule(models.Model):
    _name = 'kz.lost.rule'
    _description = 'Email Routing Rule'
    _order = 'sequence, id'

    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    sequence = fields.Integer(default=10)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, ondelete='restrict', index=True)
    sender_email = fields.Char(help='Exact sender address.')
    sender_domain = fields.Char(help='Exact domain, without @.')
    subject_contains = fields.Char()
    destination = fields.Reference(selection='_selection_models', required=True)
    match_count = fields.Integer(readonly=True, copy=False, help='Times this rule matched during automatic routing.')
    skip_count = fields.Integer(readonly=True, copy=False, help='Times this rule matched but a higher-priority rule was applied.')
    conflict_count = fields.Integer(readonly=True, copy=False, help='Times this rule matched while another rule pointed elsewhere.')
    success_count = fields.Integer(readonly=True, copy=False, help='Times automatic routing with this rule recovered the email.')
    version = fields.Integer(readonly=True, default=1, copy=False,
                             help='Increases whenever the matching conditions or destination change.')

    @api.model_create_multi
    def create(self, vals_list):
        locked = set(_STAT_FIELDS) | {'version'}
        if not self.env.su and any(locked & set(vals) for vals in vals_list):
            raise AccessError(_('Routing statistics and versions are read-only.'))
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su and (set(_STAT_FIELDS) | {'version'}) & set(vals):
            raise AccessError(_('Routing statistics and versions are read-only.'))
        if {'sender_email', 'sender_domain', 'subject_contains', 'destination', 'company_id'} & set(vals):
            result = True
            for rule in self:
                result &= super(RoutingRule, rule).write(dict(vals, version=rule.version + 1))
            return result
        return super().write(vals)

    @api.model
    def _selection_models(self):
        return self.env['kz.lost.settings']._eligible_models()

    @api.constrains('sender_email', 'sender_domain', 'subject_contains', 'destination', 'company_id')
    def _check_rule(self):
        for rule in self:
            if not any((value or '').strip() for value in (rule.sender_email, rule.sender_domain, rule.subject_contains)):
                raise ValidationError(_('Enter at least one matching condition.'))
            if rule.sender_email and len(addresses(rule.sender_email)) != 1:
                raise ValidationError(_('Enter one valid sender email address.'))
            if rule.sender_domain and ('@' in rule.sender_domain or ' ' in rule.sender_domain):
                raise ValidationError(_('Enter a domain without @ or spaces.'))
            target = rule.destination.exists() if rule.destination else False
            config = self.env['kz.lost.settings']._for_company(rule.company_id)
            if not config or not target or not config._allows_model(target._name) or target._name not in dict(self._selection_models()):
                raise ValidationError(_('Select an allowed destination model.'))
            target.check_access('read')
            target.check_access('write')
            if target.company_id != rule.company_id and not (not target.company_id and config.allow_shared_records):
                raise ValidationError(_('Destination must belong to the rule company.'))

    def _bump_stats(self, rules, column):
        """Increase one automatic-routing counter. Preview does not call this."""
        if column not in _STAT_FIELDS:
            return
        ids = tuple(rules.ids)
        if not ids:
            return
        self.env.cr.execute(SQL(
            "UPDATE kz_lost_rule SET %s = COALESCE(%s, 0) + 1 WHERE id IN %s",
            SQL.identifier(column), SQL.identifier(column), ids,
        ))
        self.browse(ids).invalidate_recordset([column])

    def _matches(self, item):
        self.ensure_one()
        senders = addresses(item.sender)
        subject = (self.subject_contains or '').strip()
        return bool(self.active and item.company_id == self.company_id and
                    (not self.sender_email or bool(addresses(self.sender_email) & senders)) and
                    (not self.sender_domain or any(a.rsplit('@', 1)[-1] == self.sender_domain.strip().lower() for a in senders)) and
                    (not subject or subject.casefold() in (item.subject or '').casefold()))

    def action_simulate(self):
        self.ensure_one()
        self.check_access('read')
        Queue = self.env['kz.lost.message']
        items = Queue.search([('company_id', '=', self.company_id.id), ('state', 'in', ['pending', 'failed'])], limit=500)
        matching = items.filtered(lambda item: self._matches(item))
        return {'type': 'ir.actions.act_window', 'name': _('Rule Preview (up to 500 candidates; no changes)'),
                'res_model': Queue._name, 'view_mode': 'list,form', 'domain': [('id', 'in', matching.ids)]}

    def action_preview_conflicts(self):
        self.ensure_one()
        self.check_access('read')
        rules = self.search([('company_id', '=', self.company_id.id), ('active', '=', True)], limit=201)
        if len(rules) > 200:
            raise UserError(_('More than 200 active rules. Reduce the set before previewing conflicts.'))
        Queue = self.env['kz.lost.message']
        items = Queue.search([('company_id', '=', self.company_id.id),
                              ('state', 'in', ['pending', 'failed'])], limit=500)
        conflicts = items.filtered(lambda item: self._matches(item) and
            len({str(rule.destination) for rule in rules if rule._matches(item)}) > 1)
        return {'type': 'ir.actions.act_window',
                'name': _('Conflicting Matches (up to 500 candidates; no changes)'),
                'res_model': Queue._name, 'view_mode': 'list,form',
                'domain': [('id', 'in', conflicts.ids)]}

    def _auto_route(self, item, cfg, target, rule, basis):
        """Route one item as the automation user; return recovered, failed or blocked."""
        try:
            with self.env.cr.savepoint():
                ok = item._route(target, 'automatic')
                if ok and rule:
                    self._bump_stats(rule, 'success_count')
        except (AccessError, UserError, ValidationError):
            item._set_auto_status('blocked', _('Automatic routing was blocked by destination validation or permissions.'))
            return 'blocked'
        if ok:
            item._log('automatic_decision', basis, target, 'automatic', rule=rule or None)
            return 'recovered'
        if item.attempts >= cfg.max_attempts:
            item._set_auto_status('limit', _('Retry limit reached. Administrator review is required.'))
            return 'failed'
        if item.failure_code in ('duplicate', 'attachment'):
            item._set_auto_status('blocked', _('Manual review is required for duplicate or damaged email data.'))
            return 'blocked'
        item._set_auto_status('failed', _('Automatic recovery failed; inspect Failure Reason and Next Automatic Retry.'))
        return 'failed'

    @api.model
    def _cron_route(self):
        settings = self.env['kz.lost.settings'].sudo().search([('auto_route', '=', True)])
        now = fields.Datetime.now()
        for cfg in settings:
            if not cfg._valid_automation_user():
                cfg.write({'last_auto_run': now,
                           'last_auto_result': _('Skipped: configure an active Recovery Manager.')})
                continue
            user = cfg.service_user_id
            rules = self.with_user(user).with_context(allowed_company_ids=[cfg.company_id.id]).sudo(False)
            Queue = rules.env['kz.lost.message']
            active_rules = rules.search([('company_id', '=', cfg.company_id.id), ('active', '=', True)], limit=201)
            if len(active_rules) > 200:
                cfg.write({'last_auto_run': now, 'last_auto_result': _('Skipped: more than 200 active rules.')})
                continue
            if not active_rules and not cfg.auto_route_suggestions:
                cfg.write({'last_auto_run': now, 'last_auto_result': _('No active routing rules.')})
                continue
            # Rotate through the backlog: unmatched/conflicting messages cannot
            # permanently monopolize the first batch. New rows are checked first.
            items = Queue.search([('company_id', '=', cfg.company_id.id),
                                  ('state', 'in', ['pending', 'failed']),
                                  ('attempts', '<', cfg.max_attempts),
                                  '|', ('failure_code', '=', False), ('failure_code', 'not in', ['duplicate', 'attachment']),
                                  '|', ('next_retry_at', '=', False), ('next_retry_at', '<=', now)],
                                 order='last_auto_check asc NULLS FIRST, received_at, id', limit=50)
            stats = dict.fromkeys(('checked', 'recovered', 'unmatched', 'conflicts', 'failed', 'blocked'), 0)
            for item in items:
                try:
                    with self.env.cr.savepoint():
                        item._lock()
                        if (item.company_id != cfg.company_id or item.state not in ('pending', 'failed')
                                or item.attempts >= cfg.max_attempts
                                or item.failure_code in ('duplicate', 'attachment')
                                or (item.next_retry_at and item.next_retry_at > now)):
                            continue
                        item.sudo().write({'last_auto_check': now})
                        stats['checked'] += 1
                        matching = active_rules.filtered(lambda rule: rule._matches(item))
                        if matching:
                            self._bump_stats(matching, 'match_count')
                        if len({str(rule.destination) for rule in matching}) > 1:
                            self._bump_stats(matching, 'conflict_count')
                            item._set_auto_status('conflict', _('Matching rules point to different destinations. Review the rules.'))
                            stats['conflicts'] += 1
                            continue
                        if matching:
                            rule = matching[0]
                            self._bump_stats(matching - rule, 'skip_count')
                            basis = _('Rule "%(rule)s" (version %(version)s) selected the destination.',
                                      rule=rule.name, version=rule.version)
                            stats[self._auto_route(item, cfg, rule.destination, rule, basis)] += 1
                            continue
                        # Only reply-thread plus exact-reference agreement may route without a rule.
                        target, level = (False, 'none')
                        if cfg.auto_route_suggestions:
                            try:
                                target, reason, level = item._suggest()
                            except (AccessError, UserError, ValidationError):
                                target, level = False, 'none'
                        if target and level == 'high':
                            basis = _('High-confidence suggestion selected the destination.')
                            stats[self._auto_route(item, cfg, target, False, basis)] += 1
                        else:
                            item._set_auto_status('no_match', _('No active rule matches this email.'))
                            stats['unmatched'] += 1
                except (AccessError, UserError, ValidationError):
                    # No customer data or raw exception content in server logs.
                    _logger.warning('Recovery queue item %s could not be evaluated by automation', item.id)
                    stats['blocked'] += 1
            cfg.write({'last_auto_run': now, 'last_auto_result':
                       _('Checked: %(checked)s; recovered: %(recovered)s; unmatched: %(unmatched)s; conflicts: %(conflicts)s; failed: %(failed)s; blocked: %(blocked)s',
                         **stats)})

    @api.model
    def _notice_sender(self, company):
        # Prefer Odoo's own notifications address, which administrators align with the outgoing server.
        getter = getattr(self.env['ir.mail_server'].sudo(), '_get_default_from_address', None)
        default_from = getter() if getter else False
        return default_from or company.partner_id.email_formatted or company.email or False

    @api.model
    def _queue_review_notice(self, cfg, user, subject, body):
        # Queue only; delivery is handled by the standard Odoo outgoing mail queue.
        sender = self._notice_sender(cfg.company_id)
        if not sender:
            _logger.warning('Recovery notification not queued for company %s: no sender address. '
                            'Set the company email or the default notifications address.', cfg.company_id.id)
            return False
        try:
            with self.env.cr.savepoint():
                self.env['mail.mail'].sudo().create({
                    'subject': subject, 'body_html': body,
                    'email_from': sender, 'email_to': user.partner_id.email,
                    'auto_delete': True})
            return True
        except (AccessError, UserError, ValidationError, ValueError) as error:
            _logger.warning('Recovery notification could not be queued for company %s: %s', cfg.company_id.id, error)
            return False

    @api.model
    def _cron_capture_alerts(self):
        # A separate five-minute batch avoids slowing or interrupting inbound mail.
        now = fields.Datetime.now()
        configs = self.env['kz.lost.settings'].sudo().search(
            ['|', ('capture_alert_enabled', '=', True), ('discuss_notify_new', '=', True)])
        for cfg in configs:
            queue = self.env['kz.lost.message'].sudo()
            if cfg.capture_alert_enabled and cfg.company_id.email:
                notified_ids = set()
                for user in cfg._alert_recipients():
                    visible = queue.with_user(user).with_context(allowed_company_ids=[cfg.company_id.id]).sudo(False)
                    try:
                        items = visible.search([('company_id', '=', cfg.company_id.id),
                                                ('state', 'in', ['pending', 'failed']),
                                                ('capture_alerted', '=', False)], order='received_at, id', limit=100)
                    except AccessError:
                        continue
                    if items and self._queue_review_notice(cfg, user, _('Lost email recovery: new messages'),
                            _('Please open Lost Email Recovery in Odoo. There are %s newly identified unresolved messages in your company.') % len(items)):
                        notified_ids.update(items.ids)
                if notified_ids:
                    queue.browse(sorted(notified_ids)).write({'capture_alerted': True})
                    cfg.last_capture_alert = now
            if cfg.discuss_notify_new and cfg.discuss_channel_id:
                items = queue.search([('company_id', '=', cfg.company_id.id),
                                      ('state', 'in', ['pending', 'failed']),
                                      ('discuss_alerted', '=', False)], limit=100)
                if items and queue._post_discuss(cfg, _('%s new lost email(s) are waiting for review in Lost Email Recovery.') % len(items)):
                    items.write({'discuss_alerted': True})

    @api.model
    def _send_reminders(self, cfg, now):
        # Generic alerts contain no body, sender, recipient or attachment information.
        queue = self.env['kz.lost.message'].sudo()
        cutoff = now - timedelta(hours=cfg.reminder_hours)
        pending = queue.search([('company_id', '=', cfg.company_id.id),
                                ('state', 'in', ['pending', 'failed']), ('received_at', '<=', cutoff),
                                '|', ('last_reminder', '=', False), ('last_reminder', '<=', cutoff)], limit=100)
        digest = cfg.digest_enabled and (not cfg.last_digest or cfg.last_digest <= now - timedelta(days=cfg.digest_days))
        if not (pending and cfg.alert_enabled or digest) or not cfg.company_id.email:
            return
        notified_ids = set()
        queued = False
        for user in cfg._alert_recipients():
            visible = queue.with_user(user).with_context(allowed_company_ids=[cfg.company_id.id]).sudo(False)
            try:
                eligible = visible.search([('id', 'in', pending.ids), ('state', 'in', ['pending', 'failed'])])
                count = visible.search_count([('company_id', '=', cfg.company_id.id), ('state', 'in', ['pending', 'failed'])])
            except AccessError:
                continue
            if count and ((eligible and cfg.alert_enabled) or digest):
                if self._queue_review_notice(cfg, user, _('Lost email recovery: backlog review'),
                        _('Please open Lost Email Recovery in Odoo. There are %s unresolved messages in your company.') % count):
                    queued = True
                    notified_ids.update(eligible.ids)
        if cfg.alert_enabled and notified_ids:
            queue.browse(sorted(notified_ids)).write({'last_reminder': now})
        if digest and queued:
            cfg.last_digest = now

    @api.model
    def _send_escalations(self, cfg, now):
        if not cfg.escalation_enabled:
            return
        queue = self.env['kz.lost.message'].sudo()
        cutoff = now - timedelta(hours=cfg.escalation_hours)
        items = queue.search([('company_id', '=', cfg.company_id.id), ('state', 'in', ['pending', 'failed']),
                              ('received_at', '<=', cutoff),
                              '|', ('escalated_at', '=', False), ('escalated_at', '<=', cutoff)], limit=100)
        if not items:
            return
        notified = False
        if cfg.company_id.email:
            for user in cfg._escalation_recipients():
                visible = queue.with_user(user).with_context(allowed_company_ids=[cfg.company_id.id]).sudo(False)
                try:
                    count = visible.search_count([('id', 'in', items.ids)])
                except AccessError:
                    continue
                if count and self._queue_review_notice(cfg, user, _('Lost email recovery: overdue messages'),
                        _('Please open Lost Email Recovery in Odoo. %(count)s messages have been unresolved for more than %(hours)s hours.',
                          count=count, hours=cfg.escalation_hours)):
                    notified = True
        if cfg.discuss_notify_new and cfg.discuss_channel_id and queue._post_discuss(
                cfg, _('%(count)s lost email(s) are overdue (more than %(hours)s hours).', count=len(items), hours=cfg.escalation_hours)):
            notified = True
        if notified:
            items.write({'escalated_at': now})
            for item in items:
                item._log('escalation', _('Escalated to managers after %s hours') % cfg.escalation_hours)

    @api.model
    def _cron_alerts(self):
        now = fields.Datetime.now()
        configs = self.env['kz.lost.settings'].sudo().search(
            ['|', '|', ('alert_enabled', '=', True), ('digest_enabled', '=', True), ('escalation_enabled', '=', True)])
        for cfg in configs:
            self._send_reminders(cfg, now)
            self._send_escalations(cfg, now)
