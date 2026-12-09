from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Domain


class DomainDependency(models.Model):
    _inherit = "domain.configuration"

    dependency_model_id = fields.Many2one("ir.model",string="Source Model",ondelete="set null",help="Model containing the dependent field.")
    dependency_field = fields.Char(string="Source Field",help="Technical field name, for example partner_id.")
    dependency_record_id = fields.Integer(string="Source Record ID",copy=False,help="Database ID of the source record.")
    dependency_target_field = fields.Char(string="Target Field",help="Field to filter on the target model.")
    dependency_domain = fields.Text(string="Evaluated Dependent Domain",compute="_compute_dependency_domain")

    dependency_status = fields.Selection([
        ("not_configured", "Not Configured"),
        ("ready", "Ready"),
        ("empty", "Source Value Empty"),
        ("unavailable", "Unavailable"),
        ("invalid", "Invalid Configuration"),
    ],string="Dependency Status",compute="_compute_dependency_domain",
    )

    dependency_message = fields.Char(string="Dependency Information",compute="_compute_dependency_domain")

    def _get_dependency_result(self):
        self.ensure_one()

        if not all([
            self.dependency_model_id,
            self.dependency_field,
            self.dependency_record_id,
            self.dependency_target_field,
            self.model_name,
        ]):
            return {
                "domain": None,
                "status": "not_configured",
                "message": _("Complete the dependency configuration."),
            }
        if self.dependency_record_id <= 0:
            raise ValidationError(_("Source Record ID must be a positive number."))

        source_name = self.dependency_model_id.model

        if (
            source_name not in self.env
            or self.model_name not in self.env
        ):
            raise ValidationError(_("Source or target model is unavailable."))

        source_model = self.env[source_name]
        source_model.check_access("read")

        field_name = self.dependency_field
        field = source_model._fields.get(field_name)

        if (
            not field
            or field_name not in source_model.fields_get(
                [field_name]
            )
            or field.type != "many2one"
        ):
            raise ValidationError(
                _("Select an accessible Many2one source field.")
            )

        source = source_model.with_context(
            active_test=False
        ).search([
            ("id", "=", self.dependency_record_id)
        ], limit=1)

        if not source:
            return {
                "domain": None,
                "status": "unavailable",
                "message": _(
                    "Source record is missing or inaccessible."
                ),
            }

        target = self.env[self.model_name]
        target.check_access("read")

        target_name = self.dependency_target_field
        target_field = target._fields.get(target_name)

        if (
            not target_field
            or target_name not in target.fields_get(
                [target_name]
            )
            or target_field.type != "many2one"
            or target_field.comodel_name != field.comodel_name
        ):
            raise ValidationError(
                _("Source and target fields must have "
                  "compatible relations.")
            )

        value = source[field_name]

        if not value:
            return {
                "domain": [("id", "=", 0)],
                "status": "empty",
                "message": _("Source field is empty. "
                             "No records will be matched."),
            }

        if not value.exists():
            return {
                "domain": None,
                "status": "unavailable",
                "message": _("The related record is unavailable."),
            }

        value.check_access("read")

        base_domain = self._evaluate_domain(self.domain)

        result = (Domain(base_domain) & Domain(target_name, "=", value.id))

        result.validate(target)

        return {
            "domain": list(result),
            "status": "ready",
            "message": _("Dependency evaluated using the "
                         "current source field value."),
        }

    def _get_dependency_domain(self):
        self.ensure_one()

        result = self._get_dependency_result()

        return result["domain"]

    @api.depends("dependency_model_id","dependency_field","dependency_record_id","dependency_target_field","model_id","domain")
    @api.depends_context("uid","company","lang","tz")
    def _compute_dependency_domain(self):

        for record in self:

            record.dependency_domain = False
            record.dependency_status = "not_configured"
            record.dependency_message = False

            try:
                result = record._get_dependency_result()

                record.dependency_domain = (
                    repr(result["domain"])
                    if result["domain"] is not None
                    else False
                )

                record.dependency_status = result["status"]
                record.dependency_message = result["message"]

            except AccessError:

                record.dependency_status = "unavailable"

                record.dependency_message = _(
                    "You do not have access to the "
                    "required source or target records."
                )

            except (
                ValidationError,
                UserError,
                ValueError,
                TypeError,
            ):

                record.dependency_status = "invalid"

                record.dependency_message = _(
                    "Check the source model, source field, "
                    "target field and base domain."
                )

    def action_refresh_dependency(self):
        self.ensure_one()
        self.check_access("read")

        self.invalidate_recordset([
            "dependency_domain",
            "dependency_status",
            "dependency_message",
        ])

        return {
            "type": "ir.actions.client",
            "tag": "reload",
        }

    def action_open_dependent_matches(self):
        self.ensure_one()
        self.check_access("read")

        result = self._get_dependency_result()

        domain = result["domain"]

        if domain is None:
            raise ValidationError(result["message"])

        return {
            "type": "ir.actions.act_window",
            "name": _("Dependent Matching Records"),
            "res_model": self.model_name,
            "view_mode": "list,form",
            "domain": domain,
            "context": {
                "active_test": not self.include_archived,
            },
            "target": "current",
        }
