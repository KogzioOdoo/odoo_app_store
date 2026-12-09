import ast

from odoo import api, models, _
from odoo.exceptions import UserError

class DomainHierarchy(models.Model):
    _inherit = "domain.configuration"

    @api.model
    def _get_hierarchy_variables(self):

        result = {
            "hierarchy_available": False,
            "direct_subordinate_user_ids": [],
            "hierarchy_user_ids": [self.env.uid],
        }

        if "hr.employee" not in self.env:
            return result

        Employee = self.env["hr.employee"]

        if not Employee.has_access("read"):
            return result

        company_domain = [
            ("company_id", "in", self.env.companies.ids),
        ]

        employees = Employee.search(
            company_domain + [
                ("user_id", "=", self.env.uid),
            ]
        )

        if not employees:
            return result

        direct = Employee.search(
            company_domain + [
                ("parent_id", "in", employees.ids),
            ]
        )

        descendants = Employee.search(
            company_domain + [
                ("id", "child_of", employees.ids),
            ]
        )

        result.update({
            "hierarchy_available": True,

            "direct_subordinate_user_ids": sorted(
                set(direct.mapped("user_id").ids)
                - {self.env.uid}
            ),

            "hierarchy_user_ids": sorted(
                set(descendants.mapped("user_id").ids)
                | {self.env.uid}
            ),
        })

        return result

    @api.model
    def get_hierarchy_variables(self):
        self.check_access("read")
        return self._get_hierarchy_variables()

    def _evaluate_domain(self, domain_text):

        hierarchy_required = False

        try:
            tree = ast.parse(
                domain_text or "[]",
                mode="eval",
            )

            hierarchy_required = any(
                isinstance(node, ast.Name)
                and node.id in (
                    "hierarchy_user_ids",
                    "direct_subordinate_user_ids",
                    "hierarchy_available",
                )
                for node in ast.walk(tree)
            )

        except (
            SyntaxError,
            ValueError,
            TypeError,
            RecursionError,
        ):
            pass

        record = self.with_context(
            _kz_hierarchy_required=hierarchy_required
        )

        return super(
            DomainHierarchy, record
        )._evaluate_domain(domain_text)

    def _get_domain_eval_context(self):

        context = super()._get_domain_eval_context()

        if self.env.context.get(
                "_kz_hierarchy_required"
        ):
            hierarchy = self._get_hierarchy_variables()

            if not hierarchy["hierarchy_available"]:
                raise UserError(
                    _(
                        "Hierarchy filters are unavailable. "
                        "Please check your employee configuration "
                        "and access permissions."
                    )
                )

            context.update(hierarchy)

        return context
