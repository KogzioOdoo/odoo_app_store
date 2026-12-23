import logging
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses

from odoo import SUPERUSER_ID, api, models
from odoo.exceptions import ValidationError
from .lost_message import MAX_BYTES
from .settings import addresses

_logger = logging.getLogger(__name__)


class MailThread(models.AbstractModel):
    _inherit = 'mail.thread'

    @api.model
    def message_process(self, model, message, custom_values=None, save_original=False,
                        strip_attachments=False, thread_id=None):
        # Keep the bytes fetchmail or the gateway handed us. message.as_bytes() later is not the same file.
        self._kz_remember_original(message)
        self._kz_capture_loop(message)
        try:
            return super().message_process(
                model, message, custom_values=custom_values, save_original=save_original,
                strip_attachments=strip_attachments, thread_id=thread_id)
        except Exception as error:
            # No-route is captured in message_route and then re-raised only when capture is declined.
            if isinstance(error, ValueError) and str(error).startswith('No possible route found for incoming message'):
                raise
            if not getattr(self.env.cr, '_kz_failure_captured', False):
                parsed = self._kz_as_message(message)
                msg_dict = self._kz_message_dict(parsed) if parsed is not None else {}
                if parsed is not None:
                    self._kz_capture_unmatched(parsed, msg_dict, 'processing', durable=True)
            raise

    @api.model
    def message_route(self, message, message_dict, model=None, thread_id=None, custom_values=None):
        # Native routing is always attempted first. No independent database commit on that path.
        try:
            routes = super().message_route(message, message_dict, model, thread_id, custom_values)
        except ValueError as error:
            text = str(error)
            rejected = self._kz_alias_rejected(message, message_dict)
            if rejected or text.startswith('No possible route found for incoming message'):
                reason = 'alias' if rejected else 'unrouted'
                if self._kz_capture_unmatched(message, message_dict, reason):
                    return []
            raise
        if not routes and not message_dict.get('is_bounce'):
            if self._kz_alias_rejected(message, message_dict):
                self._kz_capture_unmatched(message, message_dict, 'alias')
            elif (not message_dict.get('in_reply_to') and not message_dict.get('references')
                    and self._detect_write_to_catchall(message_dict)):
                # Preserve Odoo's intentional catchall bounce; retain a review copy if enabled.
                self._kz_capture_unmatched(message, message_dict, 'catchall')
        return routes

    def _message_route_process(self, message, message_dict, routes):
        try:
            return super()._message_route_process(message, message_dict, routes)
        except Exception:
            # Fetchmail rolls the whole transaction back after a processing error, so this copy is stored separately.
            if routes:
                self.env.cr._kz_failure_captured = True
                self._kz_capture_unmatched(message, message_dict, 'processing', durable=True)
            raise

    def _kz_remember_original(self, message):
        raw = message
        if isinstance(raw, str):
            raw = raw.encode('utf-8', errors='replace')
        data = getattr(raw, 'data', None)
        if data is not None and not isinstance(raw, (bytes, bytearray)):
            raw = bytes(data)
        if isinstance(raw, (bytes, bytearray)) and len(raw) <= MAX_BYTES:
            self.env.cr._kz_original_mime = bytes(raw)

    def _kz_original(self, message):
        raw = getattr(self.env.cr, '_kz_original_mime', None)
        if isinstance(raw, (bytes, bytearray)) and len(raw) <= MAX_BYTES:
            return bytes(raw), True
        if hasattr(message, 'as_bytes'):
            try:
                return message.as_bytes(), False
            except (TypeError, ValueError, LookupError):
                return None, False
        return None, False

    def _kz_as_message(self, message):
        if hasattr(message, 'get') and hasattr(message, 'as_bytes'):
            return message
        raw, _exact = self._kz_original(message)
        if not raw:
            return None
        try:
            return BytesParser(policy=policy.default).parsebytes(raw)
        except (ValueError, TypeError, LookupError):
            return None

    def _kz_message_dict(self, message):
        try:
            return self.message_parse(message, save_original=False)
        except TypeError:
            try:
                return self.message_parse(message)
            except (ValueError, TypeError, LookupError):
                return {}
        except (ValueError, TypeError, LookupError):
            return {}

    def _kz_capture_loop(self, message):
        parsed = self._kz_as_message(message)
        detector = getattr(self, '_detect_loop_headers', None)
        if parsed is None or not detector:
            return
        try:
            msg_dict = self._kz_message_dict(parsed)
            if msg_dict.get('is_bounce') or not detector(msg_dict):
                return
            self._kz_capture_unmatched(parsed, msg_dict, 'loop')
        except (ValidationError, ValueError, TypeError, UnicodeError, LookupError):
            _logger.warning('Lost email loop capture skipped')

    def _kz_gateway(self):
        server_id = self.env.context.get('fetchmail_server_id') or 0
        try:
            server_id = int(server_id)
        except (TypeError, ValueError):
            server_id = 0
        name = False
        if server_id and 'fetchmail.server' in self.env:
            server = self.env['fetchmail.server'].sudo().browse(server_id).exists()
            name = server.display_name if server else False
        if server_id:
            return ('Fetchmail: %s' % name) if name else 'Fetchmail', server_id, name
        return 'Mail Gateway', 0, False

    def _kz_alias_matches(self, alias, recipients):
        local = (alias.alias_name or '').strip().lower()
        if not local:
            return False
        domain = ''
        if 'alias_domain_id' in alias._fields and alias.alias_domain_id:
            domain = (alias.alias_domain_id.name or '').strip().lower()
        elif 'alias_domain' in alias._fields and alias.alias_domain:
            domain = str(alias.alias_domain).strip().lower()
        if domain:
            return ('%s@%s' % (local, domain)) in recipients
        return any(addr.split('@', 1)[0] == local for addr in recipients)

    def _kz_alias_blocks(self, alias, message_dict):
        contact = alias.alias_contact or 'everyone'
        if contact == 'everyone':
            return False
        email = ''
        for _name, addr in getaddresses([message_dict.get('email_from') or message_dict.get('from') or '']):
            if '@' in addr:
                email = addr.strip().lower()
                break
        Partner = self.env['res.partner'].sudo()
        if contact == 'partners':
            if not email:
                return True
            domain = [('email', '=ilike', email)]
            if 'email_normalized' in Partner._fields:
                return not Partner.search_count(['|', ('email_normalized', '=', email), ('email', '=ilike', email)], limit=1)
            return not Partner.search_count(domain, limit=1)
        if contact == 'followers':
            parent_model = alias.alias_parent_model_id.model if alias.alias_parent_model_id else False
            parent_id = alias.alias_parent_thread_id
            if not parent_model or not parent_id or parent_model not in self.env:
                return True
            parent = self.env[parent_model].sudo().browse(parent_id).exists()
            if not parent or 'message_partner_ids' not in parent._fields:
                return True
            return email not in {(partner.email or '').strip().lower() for partner in parent.message_partner_ids if partner.email}
        if contact == 'employees':
            if not email:
                return True
            partner = Partner.search([('email', '=ilike', email)], limit=1)
            return not partner.user_ids.filtered(lambda user: user.active and not user.share)
        return False

    def _kz_alias_rejected(self, message, message_dict):
        try:
            if 'mail.alias' not in self.env:
                return False
            recipients = addresses(str(message.get('To', ''))) | addresses(str(message.get('Cc', '')))
            recipients |= addresses(str(message.get('Delivered-To', '')))
            locals_ = [addr.split('@', 1)[0] for addr in recipients]
            if not locals_:
                return False
            found = self.env['mail.alias'].sudo().search([('alias_name', 'in', locals_)], limit=50)
            matched = found.filtered(lambda alias: self._kz_alias_matches(alias, recipients))
            if not matched:
                return False
            return all(self._kz_alias_blocks(alias, message_dict) for alias in matched)
        except (ValidationError, ValueError, TypeError, LookupError):
            _logger.warning('Lost email alias check skipped')
            return False

    def _kz_capture_unmatched(self, message, message_dict, reason, durable=False):
        if self.env.context.get('kz_capturing'):
            return False
        if not (self.env.su or self.env.user._is_system()) or message_dict.get('is_bounce'):
            return False
        if reason != 'loop':
            if str(message.get('Auto-Submitted', 'no')).lower() != 'no' or str(message.get('Precedence', '')).lower() in ('bulk', 'junk', 'list'):
                return False
        configs = self.env['kz.lost.settings'].sudo().search([('capture_enabled', '=', True)])
        if not configs:
            return False
        recipients = addresses(str(message.get('To', ''))) | addresses(str(message.get('Cc', '')))
        matches = configs.filtered(lambda cfg: bool(recipients & addresses(cfg.capture_recipients)))
        if len(matches) == 1:
            company = matches.company_id
            keep_raw = matches.keep_raw
        elif configs.filtered('quarantine_unknown'):
            company = self.env['res.company'].browse()
            keep_raw = False
        else:
            return False
        raw, exact = self._kz_original(message)
        if raw is None:
            return False
        gateway, server_id, server_name = self._kz_gateway()
        company_id = company.id if company else False

        def write(env, company_record):
            return env['kz.lost.message'].with_context(kz_capturing=True)._capture(
                raw, reason, company_record, keep_raw, gateway, server_id, server_name, exact)

        try:
            if not durable:
                with self.env.cr.savepoint():
                    write(self.env, company)
            else:
                # A separate connection so a fetchmail rollback cannot drop the queue row.
                # This connection writes only the capture.
                with self.env.registry.cursor() as cr:
                    env = api.Environment(cr, SUPERUSER_ID, {})
                    company_record = env['res.company'].browse(company_id) if company_id else env['res.company']
                    write(env, company_record)
                    cr.commit()
        except (ValidationError, ValueError, TypeError, UnicodeError, LookupError):
            _logger.warning('Lost email capture skipped: unsupported message format or limits')
            return False
        except Exception:
            _logger.warning('Lost email capture skipped for %s', reason)
            return False
        return True
