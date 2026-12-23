from email.utils import getaddresses

from odoo import Command, SUPERUSER_ID, api, fields, models, _
from odoo.tools import SQL
from odoo.exceptions import AccessError, ValidationError

PREFIX = 'kz_lost_mail_recovery.'

def addresses(value):
    return {address.strip().lower() for _, address in getaddresses([value or ''])
            if '@' in address}

def is_destination(model):
    return (not model._name.startswith(('kz.lost.', 'mail.', 'discuss.', 'ir.', 'res.users'))
            and not model._abstract and not model._transient
            and hasattr(model, 'message_post') and 'company_id' in model._fields)

class LostDestinationChoice(models.Model):
    """Read-only model labels for the recovery settings widget."""
    _name = 'kz.lost.destination.choice'
    _description = 'Recovery Destination Choice'
    _auto = False
    _log_access = False
    _order = 'name, id'

    name = fields.Char(readonly=True, translate=True)
    model = fields.Char(readonly=True)

    @property
    def _table_query(self):
        # Reuse ir.model IDs without giving recovery admins access to ir.model.
        names = tuple(key for key, model in self.env.registry.models.items()
                      if is_destination(model))
        return SQL("SELECT id, name, model FROM ir_model WHERE model IN %s", names or ('',))


class LostMailSettings(models.Model):
    _name = 'kz.lost.settings'
    _description = 'Lost Email Configuration'
    _rec_name = 'company_id'

    company_id = fields.Many2one('res.company', required=True,
                                 default=lambda self: self.env.company, ondelete='cascade')
    capture_enabled = fields.Boolean(help='Enable capture for the exact recipient addresses below.')
    capture_recipients = fields.Text(help='Comma-separated mailbox addresses. Use exact email addresses, not domains.')
    quarantine_unknown = fields.Boolean(help='Also capture unmatched mail without a unique company mapping. Only recovery administrators can review it.')
    keep_raw = fields.Boolean(help='Keep the complete original MIME including confidential headers. Enable only after privacy approval.')
    allowed_model_ids = fields.Many2many('ir.model', string='Allowed Models (Technical)',
                                       help='Technical storage of the allowed destination models.')
    destination_choice_ids = fields.Many2many(
        'kz.lost.destination.choice', string='Allowed Destination Models',
        compute='_compute_destination_choices', inverse='_inverse_destination_choices',
        groups=PREFIX + 'group_admin',
        help='Models that can receive recovered emails. Leave empty to allow every model that has chatter '
             'and a company field, limited by each user\'s own access rights.')
    allow_shared_records = fields.Boolean(help='Allow destinations with an empty Company field. Their native access rules still apply.')
    auto_route = fields.Boolean()
    auto_route_suggestions = fields.Boolean(string='Auto-route Reliable Suggestions',
        help='When no rule matches, also route emails whose reply thread and exact document reference '
             'agree on one single accessible record. Ambiguous matches always stay pending.')
    service_user_id = fields.Many2one('res.users', string='Automation User',
                                     domain=[('share', '=', False)],
                                     help='An internal Recovery Manager with access to this company and permitted destinations.')
    max_attempts = fields.Integer(default=3, required=True)
    retry_delay_minutes = fields.Integer(default=5, required=True,
        help='Wait this long between automatic attempts. Manual retry remains available.')
    last_auto_run = fields.Datetime(readonly=True, copy=False)
    last_auto_result = fields.Char(readonly=True, copy=False)
    capture_alert_enabled = fields.Boolean(string='New Queue Alerts',
        help='Queue one generic notification per eligible recipient for a batch of new unresolved emails. The separate New Queue Alerts scheduled action must be active.')
    last_capture_alert = fields.Datetime(readonly=True, copy=False)
    alert_enabled = fields.Boolean(string='Backlog Reminders')
    alert_user_ids = fields.Many2many('res.users', 'kz_lost_alert_user_rel', 'settings_id', 'user_id',
                                     string='Alert Recipients', domain=[('share', '=', False)])
    digest_enabled = fields.Boolean(string='Backlog Digest')
    digest_days = fields.Integer(string='Digest Every (Days)', default=1, required=True)
    escalation_enabled = fields.Boolean(string='Manager Escalation')
    escalation_hours = fields.Integer(string='Escalate After (Hours)', default=72, required=True)
    escalation_user_ids = fields.Many2many('res.users', 'kz_lost_escalation_user_rel', 'settings_id', 'user_id',
                                          string='Escalation Managers', domain=[('share', '=', False)])
    discuss_channel_id = fields.Many2one('discuss.channel', string='Discuss Channel',
                                         domain=[('channel_type', 'in', ['channel', 'group'])],
                                         help='Internal channel that receives generic recovery notifications. Use a private channel.')
    discuss_notify_new = fields.Boolean(string='Discuss: New and Overdue Emails')
    discuss_notify_result = fields.Boolean(string='Discuss: Routing Results')
    reminder_hours = fields.Integer(default=24, required=True)
    retention_days = fields.Integer(default=90, required=True)
    last_digest = fields.Datetime(readonly=True, copy=False)
    _company_unique = models.Constraint('UNIQUE(company_id)', 'Only one recovery configuration per company is allowed.')

    @api.depends('allowed_model_ids')
    def _compute_destination_choices(self):
        choices = self.env['kz.lost.destination.choice']
        for rec in self:
            rec.destination_choice_ids = choices.search([
                ('id', 'in', rec.sudo().allowed_model_ids.ids)])

    def _inverse_destination_choices(self):
        self._check_admin()
        self.check_access('write')
        choices = self.env['kz.lost.destination.choice']
        for rec in self:
            selected = set(rec.destination_choice_ids.ids)
            current = set(rec.sudo().allowed_model_ids.ids)
            valid = set(choices.search([('id', 'in', list(selected | current))]).ids)
            if selected - valid:
                raise ValidationError(_('Select valid recovery destinations.'))
            # Keep previously configured models outside the current catalog.
            desired = selected | (current - valid)
            if desired == current:
                continue
            # The ORM checks ir.model read access even for a link-only change.
            # Elevate only the validated relation after user and record checks.
            if rec.company_id not in self.env.companies and not self.env.su:
                raise AccessError(_('Select a company you have access to.'))
            rec.sudo().write({'allowed_model_ids': [Command.set(sorted(desired))]})

    @api.constrains('capture_enabled', 'capture_recipients', 'max_attempts', 'retry_delay_minutes', 'reminder_hours', 'retention_days', 'auto_route', 'service_user_id', 'company_id',
                  'digest_days', 'escalation_hours', 'discuss_channel_id', 'discuss_notify_new', 'discuss_notify_result')
    def _check_settings(self):
        for rec in self:
            if rec.capture_enabled and not addresses(rec.capture_recipients):
                raise ValidationError(_('Enter at least one exact incoming mailbox address.'))
            if not 1 <= rec.max_attempts <= 10 or rec.reminder_hours < 1 or rec.retention_days < 1:
                raise ValidationError(_('Use 1–10 attempts and positive reminder and retention periods.'))
            if rec.digest_days < 1 or rec.escalation_hours < 1:
                raise ValidationError(_('Digest frequency and escalation delay must be positive.'))
            if (rec.discuss_notify_new or rec.discuss_notify_result) and not rec.discuss_channel_id:
                raise ValidationError(_('Select a Discuss channel to enable Discuss notifications.'))
            if not 1 <= rec.retry_delay_minutes <= 1440:
                raise ValidationError(_('Automatic retry delay must be between 1 and 1440 minutes.'))
            if rec.auto_route and not rec._valid_automation_user():
                raise ValidationError(_('Choose an active internal Recovery Manager in this company. Superuser automation is not allowed.'))
            if rec.service_user_id and (rec.service_user_id.share or rec.company_id not in rec.service_user_id.company_ids):
                raise ValidationError(_('The automation user must be internal and allowed in this company.'))

    def _valid_automation_user(self):
        self.ensure_one()
        user = self.service_user_id
        return bool(user and user.id != SUPERUSER_ID and user.active and not user.share
                    and self.company_id in user.company_ids
                    and user.with_user(user).has_group(PREFIX + 'group_manager'))

    def _alert_recipients(self):
        self.ensure_one()
        return self.alert_user_ids.filtered(
            lambda u: u.active and not u.share and self.company_id in u.company_ids
            and u.with_user(u).has_group(PREFIX + 'group_user') and u.partner_id.email)

    def _escalation_recipients(self):
        self.ensure_one()
        return self.escalation_user_ids.filtered(
            lambda u: u.active and not u.share and self.company_id in u.company_ids
            and u.with_user(u).has_group(PREFIX + 'group_manager') and u.partner_id.email)

    def _allows_model(self, model_name):
        # An empty allowlist permits every eligible threaded model; user access still applies.
        self.ensure_one()
        return not self.allowed_model_ids or model_name in self.allowed_model_ids.mapped('model')

    @api.model
    def _for_company(self, company):
        return self.sudo().search([('company_id', '=', company.id)], limit=1) if company else self.browse()

    @api.model
    def _check_admin(self):
        if not (self.env.su or self.env.user.has_group(PREFIX + 'group_admin')):
            raise AccessError(_('Recovery administrator access is required.'))

    @api.model
    def _eligible_models(self):
        configs = self.sudo().search([('company_id', 'in', self.env.companies.ids)])
        names = set()
        for cfg in configs:
            if cfg.allowed_model_ids:
                names.update(cfg.allowed_model_ids.mapped('model'))
            else:
                names.update(key for key, model in self.env.registry.models.items() if is_destination(model))
        result = []
        for name in names:
            if name in self.env and is_destination(self.env[name]) and self.env[name].has_access('read'):
                label = self.env['ir.model'].sudo()._get(name).name or name
                result.append((name, label))
        return sorted(result, key=lambda pair: pair[1])
