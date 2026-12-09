import difflib

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError


class DomainRevision(models.Model):
    _name = "domain.revision"
    _description = "Domain Revision History"
    _order = "id desc"

    configuration_id = fields.Many2one(
        "domain.configuration",
        required=True,
        ondelete="cascade",
        index=True,
    )

    version_number = fields.Integer(
        string="Version",
        compute="_compute_version_number",
    )

    previous_domain = fields.Text(
        string="Previous Domain",
        readonly=True,
    )

    new_domain = fields.Text(
        string="New Domain",
        readonly=True,
    )

    changed_by = fields.Many2one(
        "res.users",
        string="Changed By",
        readonly=True,
    )

    changed_on = fields.Datetime(
        string="Changed On",
        readonly=True,
        default=fields.Datetime.now,
    )

    model_name = fields.Char(
        string="Previous Model",
        readonly=True,
    )

    new_model_name = fields.Char(
        string="New Model",
        readonly=True,
    )

    domain_comparison = fields.Text(
        string="Domain Comparison",
        compute="_compute_domain_comparison",
    )

    @api.depends("configuration_id")
    def _compute_version_number(self):
        for record in self:
            record.version_number = 0

            if (
                    isinstance(record.id, int)
                    and record.id > 0
                    and record.configuration_id
            ):
                record.version_number = self.search_count([
                    (
                        "configuration_id",
                        "=",
                        record.configuration_id.id,
                    ),
                    ("id", "<=", record.id),
                ])

    @api.depends(
        "previous_domain",
        "new_domain",
        "model_name",
        "new_model_name",
    )
    def _compute_domain_comparison(self):
        for record in self:

            previous = (
                record.previous_domain or "[]"
            ).splitlines()

            current = (
                record.new_domain or "[]"
            ).splitlines()

            changes = list(
                difflib.unified_diff(
                    previous,
                    current,
                    fromfile=_("Previous Domain"),
                    tofile=_("New Domain"),
                    lineterm="",
                )
            )

            if (
                record.new_model_name
                and record.model_name
                != record.new_model_name
            ):
                changes.insert(
                    0,
                    _("Model changed: %s → %s")
                    % (
                        record.model_name,
                        record.new_model_name,
                    ),
                )

            record.domain_comparison = (
                "\n".join(changes)
                or _("No domain changes")
            )

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            raise AccessError(
                _("Revision history is generated automatically.")
            )

        return super().create(vals_list)

    def write(self, vals):
        raise AccessError(
            _("Revision history cannot be modified.")
        )

    def unlink(self):
        if not self.env.su:
            raise AccessError(
                _("Revision history cannot be deleted manually.")
            )

        return super().unlink()

    def action_compare_versions(self):
        self.ensure_one()
        self.check_access("read")

        return {
            "type": "ir.actions.act_window",
            "name": _("Domain Comparison"),
            "res_model": "domain.revision",
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }

    def action_restore_version(self):
        self.ensure_one()
        self.check_access("read")

        configuration = self.configuration_id
        configuration.check_access("write")

        if configuration.model_name != self.model_name:
            raise UserError(
                _("The target model has changed. "
                  "This revision cannot be restored.")
            )

        configuration.write({
            "domain": self.previous_domain or "[]",
        })

        return {
            "type": "ir.actions.client",
            "tag": "reload",
        }


class DomainConfiguration(models.Model):
    _inherit = "domain.configuration"

    revision_ids = fields.One2many(
        "domain.revision",
        "configuration_id",
        string="Revision History",
        readonly=True,
        copy=False,
    )

    def write(self, vals):
        self.check_access("write")

        previous_values = {}

        if "domain" in vals or "model_id" in vals:
            previous_values = {
                record.id: (
                    record.domain,
                    record.model_name,
                )
                for record in self
            }

        result = super().write(vals)

        for record in self:

            if record.id not in previous_values:
                continue

            previous_domain, previous_model = (
                previous_values[record.id]
            )

            if (
                previous_domain != record.domain
                or previous_model != record.model_name
            ):
                self.env["domain.revision"].sudo().create({
                    "configuration_id": record.id,
                    "previous_domain": previous_domain,
                    "new_domain": record.domain,
                    "model_name": previous_model,
                    "new_model_name": record.model_name,
                    "changed_by": self.env.uid,
                    "changed_on": fields.Datetime.now(),
                })

        return result
