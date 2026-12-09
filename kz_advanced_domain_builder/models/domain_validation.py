from odoo import models, _
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Domain

class DomainValidation(models.Model):
    _inherit = "domain.configuration"

    def _get_unavailable_record_warnings(self, domain):
        self.ensure_one()

        warnings = []
        model = self.env[self.model_name]

        for condition in domain:

            if (
                not isinstance(condition, (tuple, list))
                or len(condition) != 3
            ):
                continue

            path, operator, value = condition

            if not isinstance(path, str) or "." in path:
                continue

            info = model.fields_get([path]).get(path)

            if not info or info["type"] not in (
                "many2one",
                "many2many",
                "one2many",
            ):
                continue

            if operator not in (
                "=", "!=", "in", "not in"
            ):
                continue

            if type(value) is int and value > 0:
                record_ids = [value]

            elif isinstance(value, (list, tuple)):
                record_ids = [
                    item for item in value
                    if type(item) is int and item > 0
                ]

            else:
                continue

            if not record_ids:
                continue

            relation = self.env[info["relation"]]

            if not relation.has_access("read"):
                warnings.append(
                    _(
                        "Referenced records in %s "
                        "cannot be verified."
                    ) % info["string"]
                )
                continue

            available = relation.with_context(
                active_test=False
            ).search([
                ("id", "in", record_ids)
            ])

            missing = (
                set(record_ids) - set(available.ids)
            )

            if missing:
                warnings.append(
                    _(
                        "%s contains %s missing "
                        "or inaccessible record(s)."
                    ) % (
                        info["string"],
                        len(missing),
                    )
                )

        return warnings

    def action_validate_domain(self):
        self.ensure_one()
        self.check_access("read")

        status = "valid"
        messages = []

        try:

            if (
                not self.model_name
                or self.model_name not in self.env
            ):
                raise ValidationError(
                    _("Target model is unavailable.")
                )

            model = self.env[self.model_name]
            model.check_access("read")

            domain = self._evaluate_domain(self.domain)

            Domain(domain).validate(model)

            warnings = (
                self._get_unavailable_record_warnings(
                    domain
                )
            )

            messages.extend(warnings)

            count = model.with_context(
                active_test=not self.include_archived
            ).search_count(
                domain,
                limit=10001,
            )

            if not domain:
                messages.append(
                    _(
                        "Empty domain: all accessible "
                        "records are eligible to match."
                    )
                )
                status = "warning"

            if count == 0:
                messages.append(
                    _("No matching records found.")
                )
                status = "warning"

            elif count > 10000:
                messages.append(
                    _(
                        "More than 10,000 records match. "
                        "Consider adding more conditions."
                    )
                )
                status = "warning"

            else:
                messages.append(
                    _("Matching records: %s") % count
                )

            if warnings:
                status = "warning"

            if status == "valid":
                messages.insert(
                    0,
                    _("Domain validation successful.")
                )

        except AccessError:

            status = "invalid"

            messages = [
                _(
                    "Required records or models "
                    "are inaccessible."
                )
            ]

        except (
            ValidationError,
            UserError,
            ValueError,
            TypeError,
            KeyError,
            SyntaxError,
            RecursionError,
        ):

            status = "invalid"

            messages = [
                _(
                    "Invalid domain. Check the target "
                    "model, fields, operators and values."
                )
            ]

        notification_types = {
            "valid": "success",
            "warning": "warning",
            "invalid": "danger",
        }

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Domain Validation"),
                "message": "\n".join(messages),
                "type": notification_types[status],
                "sticky": True,
            },
        }
    
