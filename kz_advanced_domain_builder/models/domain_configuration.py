import ast
import pytz

from datetime import datetime, time
from dateutil.relativedelta import relativedelta

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Domain
from odoo.tools import date_utils


class DomainConfiguration(models.Model):
    _name = 'domain.configuration'
    _description = 'Domain Configuration'
    _order = 'name'

    name = fields.Char(string='Configuration Name',required=True,help='Enter a meaningful name to identify and reuse this domain configuration.')
    model_id = fields.Many2one('ir.model',string='Target Model',required=True,ondelete='cascade',help='Select the Odoo model whose records you want to filter.')
    model_name = fields.Char(related='model_id.model',string='Technical Model Name',readonly=True,help='Technical name of the selected target model.')
    available_model_ids = fields.Many2many("ir.model",string="Available Models",compute="_compute_available_model_ids",compute_sudo=False)
    domain = fields.Text(string='Domain',default='[]',required=True,help='Define conditions to filter records of the selected model. An empty domain matches all accessible records, subject to the current context.')
    description = fields.Text(string='Description',help='Describe the purpose and intended usage of this domain configuration.')
    active = fields.Boolean(default=True,help='Archive this configuration to hide it from default searches without deleting it.')
    category_id = fields.Many2one("domain.category",string="Category",ondelete="set null",index=True,help="Organize saved domain configurations by category.")
    is_template = fields.Boolean(string="Is a Template",default=False,index=True,help="Enable this option to reuse this domain ""configuration as a template.")
    template_id = fields.Many2one("domain.configuration",string="Source Template",domain=[("is_template", "=", True)],readonly=True,copy=False,ondelete="set null",help="The template used to create this configuration.")
    template_key = fields.Char(string="Standard Template Key",readonly=True,copy=False,index=True)
    owner_id = fields.Many2one("res.users",string="Owner",required=True,default=lambda self: self.env.user,index=True,copy=False,ondelete="restrict")

    visibility = fields.Selection([
        ("private", "Private"),
        ("users", "Shared Users"),
        ("groups", "Shared Groups"),
        ("company", "Company"),
    ],string="Visibility",default="private",required=True,index=True,copy=False)

    company_id = fields.Many2one("res.company",string="Company",required=True,default=lambda self: self.env.company,index=True,copy=False)
    shared_user_ids = fields.Many2many("res.users","domain_configuration_user_rel","configuration_id","user_id",string="Shared Users",domain=[("share", "=", False)],copy=False)

    shared_group_ids = fields.Many2many("res.groups","domain_configuration_group_rel","configuration_id","group_id",string="Shared Groups",copy=False)
    _unique_template_key = models.Constraint("UNIQUE(template_key, company_id)","This standard template already exists ""for the selected company.")

    @api.depends_context("uid", "company")
    def _compute_available_model_ids(self):

        model_records = self.env["ir.model"].search([("transient", "=", False),])
        available_ids = []
        for model_record in model_records:
            model_name = model_record.model
            if model_name not in self.env:
                continue
            model = self.env[model_name]
            if model._abstract or model._transient:
                continue
            if model_name == "_unknown":
                continue
            if not model.has_access("read"):
                continue
            available_ids.append(model_record.id)

        for record in self:
            record.available_model_ids = available_ids
            
    def _get_domain_eval_context(self):
        timezone_name = (
                self.env.context.get("tz")
                or self.env.user.tz
                or "UTC"
        )

        try:
            timezone = pytz.timezone(timezone_name)
        except pytz.UnknownTimeZoneError:
            timezone = pytz.UTC

        today = datetime.now(timezone).date()
        quarter_start = date_utils.start_of(today, "quarter")

        boundaries = {
            "last_quarter_start":quarter_start - relativedelta(months=3),
            "this_quarter_start":quarter_start,
            "next_quarter_start":quarter_start + relativedelta(months=3),
            "following_quarter_start":quarter_start + relativedelta(months=6),
        }

        context = {
            "uid": self.env.uid,
            "company_id": self.env.company.id,
            "allowed_company_ids": self.env.companies.ids,
        }

        for key, date_value in boundaries.items():
            context[key] = fields.Date.to_string(date_value)

            local_datetime = timezone.localize(datetime.combine(date_value, time.min))

            utc_datetime = local_datetime.astimezone(pytz.UTC).replace(tzinfo=None)

            context[f"{key}_utc"] = (fields.Datetime.to_string(utc_datetime))

        return context

    def _evaluate_domain(self, domain_text):
        if domain_text and (
                not isinstance(domain_text, str)
                or len(domain_text) > 100000
        ):
            raise ValidationError(_("Invalid or excessively large domain expression."))

        context = self._get_domain_eval_context()

        try:
            tree = ast.parse(domain_text or "[]",mode="eval")

            for node in ast.walk(tree):

                if isinstance(node, ast.Name):
                    if node.id not in context:
                        raise ValueError(
                            f"Unsupported variable: {node.id}"
                        )

                elif not isinstance(
                    node,
                    (
                        ast.Expression,
                        ast.List,
                        ast.Tuple,
                        ast.Constant,
                        ast.Load,
                        ast.Subscript,
                        ast.UnaryOp,
                        ast.USub,
                        ast.UAdd,
                    ),
                ):
                    raise ValueError(
                        "Unsupported domain expression."
                    )

            for node in ast.walk(tree):
                if isinstance(node, ast.Subscript):
                    if not (
                        isinstance(node.value, ast.Name)
                        and node.value.id == "allowed_company_ids"
                        and isinstance(node.slice, ast.Constant)
                        and type(node.slice.value) is int
                        and node.slice.value == 0
                    ):
                        raise ValueError(
                            "Unsupported company expression."
                        )

            class ResolveVariables(ast.NodeTransformer):

                def visit_Name(self, node):
                    return ast.parse(
                        repr(context[node.id]),
                        mode="eval",
                    ).body

                def visit_Subscript(self, node):
                    return ast.Constant(
                        value=context["company_id"]
                    )

            tree = ResolveVariables().visit(tree)
            result = ast.literal_eval(tree)

            if not isinstance(result, list):
                raise ValueError(
                    "Domain must be a list."
                )

            return result

        except (
            SyntaxError,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            RecursionError,
        ) as error:
            raise ValidationError(
                _("Invalid domain: %s") % str(error)
            ) from error

    @api.constrains("domain", "model_id")
    def _check_domain_configuration(self):
        for record in self:

            if not record.model_id:
                continue

            model_name = record.model_id.model

            if model_name not in self.env:
                raise ValidationError(
                    _("The selected model is unavailable.")
                )

            try:
                model = self.env[model_name]

                model.check_access("read")

                domain = record._evaluate_domain(
                    record.domain
                )

                Domain(domain).validate(model)

                model.search(domain, limit=1)

            except AccessError as error:
                raise ValidationError(
                    _("You do not have permission to "
                      "evaluate this domain.")
                ) from error

            except (ValueError, TypeError, UserError) as error:
                raise ValidationError(
                    _("Domain validation failed: %s")
                    % str(error)
                ) from error

    @api.model
    def get_value_suggestions(self, model_name, field_path, query=""):
        self.check_access("read")
        if not isinstance(model_name, str):
            return []

        if not isinstance(field_path, str):
            return []

        if not isinstance(query, str):
            return []

        query = query.strip()[:100]

        if len(query) < 2:
            return []

        if model_name not in self.env:
            return []

        parts = field_path.split(".")

        if len(parts) > 5:
            return []

        try:
            model = self.env[model_name]

            for part in parts[:-1]:
                model.check_access("read")

                field_info = model.fields_get([part]).get(part)

                if not field_info:
                    return []

                if field_info.get("type") not in (
                    "many2one",
                    "one2many",
                    "many2many",
                ):
                    return []

                relation = field_info.get("relation")

                if not relation or relation not in self.env:
                    return []

                model = self.env[relation]

            model.check_access("read")

            field_name = parts[-1]
            field_info = model.fields_get([field_name]).get(field_name)
            field = model._fields.get(field_name)

            if not field_info or not field:
                return []

            if field.type != "char" or not field.store:
                return []

            records = model.search_read(
                [(field_name, "ilike", query)],
                [field_name],limit=50,
            )

            values = list(dict.fromkeys(
                record[field_name]
                for record in records
                if record.get(field_name)
            ))

            return values[:10]

        except (AccessError, UserError):
            return []

    def action_use_template(self):
        self.ensure_one()

        self.check_access("read")

        if not self.is_template:
            raise UserError(
                _("Only domain templates can be reused.")
            )

        configuration = self.copy({
            "name": _("%s (Copy)") % self.name,
            "is_template": False,
            "template_id": self.id,
            "template_key": False,
            "active": True,
            "owner_id": self.env.uid,
            "company_id": self.company_id.id,
            "visibility": "private",
            "shared_user_ids": [(5, 0, 0)],
            "shared_group_ids": [(5, 0, 0)],
        })

        return {
            "type": "ir.actions.act_window",
            "name": _("Domain Configuration"),
            "res_model": "domain.configuration",
            "res_id": configuration.id,
            "view_mode": "form",
            "target": "current",
        }

    @api.model
    def _get_standard_templates(self):
        return [
            (
                "sales_my_orders",
                _("My Sales Orders"),
                "sale.order",
                "Sales",
                "[('user_id', 'in', [uid])]",
            ),
            (
                "sales_confirmed",
                _("Confirmed Sales Orders"),
                "sale.order",
                "Sales",
                "[('state', '=', 'sale')]",
            ),
            (
                "sales_quotations",
                _("Open Quotations"),
                "sale.order",
                "Sales",
                "[('state', 'in', ['draft', 'sent'])]",
            ),
            (
                "contacts_customers",
                _("Active Customers"),
                "res.partner",
                "Contacts",
                "[('active', '=', True), "
                "('customer_rank', '>', 0)]",
            ),
            (
                "products_active",
                _("Active Products"),
                "product.template",
                "Products",
                "[('active', '=', True)]",
            ),
            (
                "inventory_pending",
                _("Pending Transfers"),
                "stock.picking",
                "Inventory",
                "[('state', 'not in', ['done', 'cancel'])]",
            ),
            (
                "account_unpaid",
                _("Unpaid Customer Invoices"),
                "account.move",
                "Accounting",
                "[('move_type', '=', 'out_invoice'), "
                "('state', '=', 'posted'), "
                "('payment_state', 'in', "
                "['not_paid', 'partial'])]",
            ),
            (
                "activities_my",
                _("My Activities"),
                "mail.activity",
                "Activities",
                "[('user_id', 'in', [uid])]",
            ),
        ]

    def action_load_standard_templates(self):
        if not self._is_domain_manager():
            raise AccessError(
                _("Only administrators can load standard templates.")
            )

        self.env["domain.configuration"].check_access("create")
        created = 0
        skipped = 0

        Category = self.env["domain.category"].with_context(
            lang="en_US"
        )
        Model = self.env["ir.model"]

        for key, name, model_name, category, domain in (
            self._get_standard_templates()
        ):
            if model_name not in self.env:
                skipped += 1
                continue

            existing = self.with_context(
                active_test=False
            ).search([
                ("template_key", "=", key),
                ("company_id", "=", self.env.company.id),
            ], limit=1)

            if existing:
                skipped += 1
                continue

            model_record = Model.search([
                ("model", "=", model_name)
            ], limit=1)

            if not model_record:
                skipped += 1
                continue

            try:
                with self.env.cr.savepoint():

                    category_record = Category.search([
                        ("name", "=", category)
                    ], limit=1)

                    if not category_record:
                        category_record = Category.create({
                            "name": category,
                        })

                    self.create({
                        "name": name,
                        "model_id": model_record.id,
                        "category_id": category_record.id,
                        "domain": domain,
                        "is_template": True,
                        "template_key": key,
                        "visibility": "company",
                        "company_id": self.env.company.id,
                    })

                created += 1

            except (AccessError, ValidationError, UserError):
                skipped += 1

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Standard Templates"),
                "message": _(
                    "%s templates created, %s skipped."
                ) % (created, skipped),
                "type": "success" if created else "info",
                "sticky": False,
                "next": {
                    "type": "ir.actions.client",
                    "tag": "reload",
                },
            },
        }

    def _is_domain_manager(self):
        return (
            self.env.su
            or self.env.user.has_group("base.group_system")
            or self.env.user.has_group(
                "kz_advanced_domain_builder.group_domain_manager"
            )
        )

    @api.model_create_multi
    def create(self, vals_list):
        defaults = self.default_get(["company_id", "template_id"])
        secured = []
        for values in vals_list:
            vals = dict(values)
            vals.setdefault("company_id", defaults.get("company_id") or self.env.company.id)
            vals.setdefault("template_id", defaults.get("template_id") or False)
            self._validate_destination(vals)
            if not self._is_domain_manager():
                if vals.get("template_key"):
                    raise AccessError(_("Only administrators can create standard templates."))
                vals.update(owner_id=self.env.uid, template_key=False)
            secured.append(vals)
        return super().create(secured)

    def _validate_destination(self, vals):
        if "company_id" in vals and not self.env.su and vals["company_id"] not in self.env.companies.ids:
            raise AccessError(_("Select an enabled company."))
        if vals.get("template_id"):
            source = self.browse(vals["template_id"])
            source.check_access("read")
            if not source.exists() or not source.is_template:
                raise ValidationError(_("Invalid source template."))
            if "company_id" in vals and source.company_id.id != vals["company_id"]:
                raise ValidationError(_("Source template must belong to the same company."))

    def write(self, vals):
        self.check_access("write")
        if not self._is_domain_manager() and {"owner_id", "template_key"} & vals.keys():
            raise AccessError(_("Ownership and standard template keys are protected."))
        for record in self:
            if "company_id" in vals or "template_id" in vals:
                self._validate_destination({"company_id": vals.get("company_id", record.company_id.id),
                                            "template_id": vals.get("template_id", record.template_id.id)})
        return super().write(vals)

    @api.constrains(
        "owner_id",
        "company_id",
        "visibility",
        "shared_user_ids",
        "shared_group_ids",
    )
    def _check_sharing_configuration(self):
        for record in self:

            if record.company_id not in record.owner_id.sudo().company_ids:
                raise ValidationError(
                    _("The owner must have access "
                      "to the selected company.")
                )

            if record.visibility == "users":
                if not record.shared_user_ids:
                    raise ValidationError(
                        _("Select at least one user.")
                    )

                for user in record.shared_user_ids:
                    if user.sudo().share:
                        raise ValidationError(
                            _("Only internal users can be selected.")
                        )

                    if record.company_id not in user.sudo().company_ids:
                        raise ValidationError(
                            _("Shared users must have access "
                              "to the selected company.")
                        )

            if record.visibility == "groups":
                if not record.shared_group_ids:
                    raise ValidationError(
                        _("Select at least one security group.")
                    )
