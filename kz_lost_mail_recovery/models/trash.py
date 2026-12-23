from odoo import fields, models, _
from odoo.exceptions import AccessError, UserError


class TrashedMessage(models.Model):
    """An ordinary chatter message removed from its record, with enough data to put it back."""
    _name = 'kz.lost.trashed'
    _description = 'Trashed Message'
    _order = 'create_date desc, id desc'
    _rec_name = 'subject'

    mail_message_id = fields.Many2one('mail.message', required=True, ondelete='cascade', index=True, readonly=True)
    company_id = fields.Many2one('res.company', required=True, ondelete='restrict', index=True, readonly=True)
    source_model = fields.Char(required=True, readonly=True)
    source_res_id = fields.Integer(required=True, readonly=True)
    source_name = fields.Char(readonly=True)
    subject = fields.Char(readonly=True)
    author_id = fields.Many2one('res.partner', readonly=True, ondelete='set null')
    reason = fields.Char(readonly=True)
    state = fields.Selection([('trashed', 'Trashed'), ('restored', 'Restored')], default='trashed', required=True, readonly=True, index=True)
    trashed_by = fields.Many2one('res.users', readonly=True, ondelete='set null')

    def _move_files(self, message, old_model, old_res_id, new_model, new_res_id):
        files = message.sudo().attachment_ids.filtered(lambda attachment: attachment.res_model == old_model and attachment.res_id == old_res_id)
        if files:
            files.write({'res_model': new_model, 'res_id': new_res_id})

    def action_restore(self):
        self.ensure_one()
        self.env['kz.lost.settings']._check_admin()
        self.check_access('write')
        if self.state != 'trashed':
            raise UserError(_('This message is already restored.'))
        if self.source_model not in self.env:
            raise UserError(_('The original document type is no longer available.'))
        target = self.env[self.source_model].browse(self.source_res_id).exists()
        if not target:
            raise UserError(_('The original document no longer exists.'))
        target.check_access('write')
        message = self.mail_message_id.exists()
        if not message:
            raise UserError(_('The message no longer exists.'))
        self.env.cr.execute('SELECT id FROM mail_message WHERE id=%s FOR UPDATE', [message.id])
        company = target.company_id if 'company_id' in target._fields else self.company_id
        if company and company != self.company_id:
            raise AccessError(_('Messages cannot be restored into another company.'))
        message.sudo().write({
            'model': self.source_model,
            'res_id': self.source_res_id,
            'record_company_id': self.company_id.id,
        })
        self._move_files(message, self._name, self.id, self.source_model, self.source_res_id)
        self.sudo().write({'state': 'restored'})
        self.env['kz.lost.history'].sudo().create({
            'company_id': self.company_id.id,
            'subject_snapshot': self.subject or _('(No subject)'),
            'operation': 'restore_message',
            'outcome': _('Message restored to %s') % self.source_name,
            'actor_id': self.env.uid,
            'destination_model': self.source_model,
            'destination_id': self.source_res_id,
            'mode': 'manual',
        })
        return {'type': 'ir.actions.act_window', 'name': _('Related Document'),
                'res_model': self.source_model, 'res_id': self.source_res_id,
                'view_mode': 'form', 'target': 'current'}


class MailMessage(models.Model):
    _inherit = 'mail.message'

    def action_trash(self):
        if len(self) != 1:
            raise UserError(_('Trash one message at a time.'))
        self.ensure_one()
        Settings = self.env['kz.lost.settings']
        Settings._check_admin()
        message = self.exists()
        old_model, old_res_id = message.model, message.res_id
        if (not message or not old_model or old_model not in self.env or not old_res_id
                or message.message_type not in ('comment', 'email')
                or old_model.startswith(('kz.lost.', 'discuss.', 'mail.'))):
            raise UserError(_('Only ordinary messages attached to business records can be trashed.'))
        if self.env['kz.lost.trashed'].sudo().search_count([
                ('mail_message_id', '=', message.id), ('state', '=', 'trashed')], limit=1):
            raise UserError(_('This message is already in the trash.'))
        self.env.cr.execute('SELECT id FROM mail_message WHERE id=%s FOR UPDATE', [message.id])
        source = self.env[old_model].browse(old_res_id).exists()
        if not source:
            raise UserError(_('The record this message is attached to no longer exists.'))
        source.check_access('write')
        company = source.company_id if 'company_id' in source._fields and source.company_id else message.record_company_id
        if not company or company not in self.env.companies:
            raise AccessError(_('Only messages in an enabled company can be trashed.'))
        summary = '%s: %s' % (self.env['ir.model']._get(old_model).name, source.display_name)
        trash = self.env['kz.lost.trashed'].sudo().create({
            'mail_message_id': message.id,
            'company_id': company.id,
            'source_model': old_model,
            'source_res_id': old_res_id,
            'source_name': summary[:256],
            'subject': message.subject or message.record_name or _('(No subject)'),
            'author_id': message.author_id.id,
            'trashed_by': self.env.uid,
        })
        message.sudo().write({'model': trash._name, 'res_id': trash.id, 'record_company_id': company.id})
        trash._move_files(message, old_model, old_res_id, trash._name, trash.id)
        self.env['kz.lost.history'].sudo().create({
            'company_id': company.id,
            'subject_snapshot': trash.subject,
            'operation': 'trash',
            'outcome': _('Message removed from %s') % summary,
            'actor_id': self.env.uid,
            'destination_model': old_model,
            'destination_id': old_res_id,
            'mode': 'manual',
        })
        return {'type': 'ir.actions.act_window', 'name': _('Trashed Messages'),
                'res_model': 'kz.lost.trashed', 'res_id': trash.id, 'view_mode': 'form', 'target': 'current'}
