import ast
import json

from odoo import models, _
from odoo.exceptions import ValidationError

class DomainTransfer(models.Model):
    _inherit = "domain.configuration"

    def _get_transfer_field(self, path):
        self.ensure_one()

        if not isinstance(path, str) or "." in path:
            raise ValidationError(
                _("Relational field paths are not supported for transfer.")
            )

        model = self.env[self.model_name]
        model.check_access("read")

        info = model.fields_get([path]).get(path)

        if not info:
            raise ValidationError(
                _("Field is unavailable: %s") % path
            )

        return info

    def _export_external_id(self, relation, record_id):

        if type(record_id) is not int or record_id <= 0:
            raise ValidationError(
                _("Invalid relational record ID.")
            )

        model = self.env[relation]
        model.check_access("read")

        record = model.with_context(
            active_test=False
        ).search([
            ("id", "=", record_id)
        ], limit=1)

        if not record:
            raise ValidationError(
                _("Referenced record is unavailable: %s")
                % record_id
            )

        external_id = record.get_external_id().get(
            record.id
        )

        if not external_id:
            raise ValidationError(
                _("Record %s has no External ID.")
                % record.display_name
            )

        return external_id

    def _import_external_id(self, relation, external_id):

        if not isinstance(external_id, str):
            raise ValidationError(
                _("Invalid External ID.")
            )

        record = self.env.ref(
            external_id,
            raise_if_not_found=False,
        )

        if (
            not record
            or not record.exists()
            or record._name != relation
        ):
            raise ValidationError(
                _("Missing or incompatible External ID: %s")
                % external_id
            )

        record.check_access("read")

        return record.id

    def _transfer_dynamic_expression(self, node):

        expression = ast.unparse(node)

        allowed = {
            "uid",
            "[uid]",
            "company_id",
            "allowed_company_ids",
            "allowed_company_ids[0]",
            "[allowed_company_ids[0]]",

            "hierarchy_user_ids",
            "direct_subordinate_user_ids",

            # Date quarter boundaries
            "last_quarter_start",
            "this_quarter_start",
            "next_quarter_start",
            "following_quarter_start",

            # Datetime quarter boundaries (UTC)
            "last_quarter_start_utc",
            "this_quarter_start_utc",
            "next_quarter_start_utc",
            "following_quarter_start_utc",
        }

        return expression if expression in allowed else None

    def _validate_transfer_expression(
        self, path, operator, info, expression
    ):
        field_type = info.get("type")
        relation = info.get("relation")

        user_scalar = {"uid"}

        user_list = {
            "[uid]",
            "hierarchy_user_ids",
            "direct_subordinate_user_ids",
        }

        company_scalar = {
            "company_id",
            "allowed_company_ids[0]",
        }

        company_list = {
            "allowed_company_ids",
            "[allowed_company_ids[0]]",
        }

        date_expressions = {
            "last_quarter_start",
            "this_quarter_start",
            "next_quarter_start",
            "following_quarter_start",
        }

        datetime_expressions = {
            f"{value}_utc"
            for value in date_expressions
        }

        valid = False

        if path != "id":

            if expression in user_scalar:
                valid = (
                    field_type == "many2one"
                    and relation == "res.users"
                    and operator in ("=", "!=")
                )

            elif expression in user_list:
                valid = (
                    field_type == "many2one"
                    and relation == "res.users"
                    and operator in ("in", "not in")
                )

            elif expression in company_scalar:
                valid = (
                    field_type == "many2one"
                    and relation == "res.company"
                    and operator in ("=", "!=")
                )

            elif expression in company_list:
                valid = (
                    field_type == "many2one"
                    and relation == "res.company"
                    and operator in ("in", "not in")
                )

            elif expression in date_expressions:
                valid = (
                    field_type == "date"
                    and operator in (
                        "=", "!=", ">", "<", ">=", "<="
                    )
                )

            elif expression in datetime_expressions:
                valid = (
                    field_type == "datetime"
                    and operator in (
                        "=", "!=", ">", "<", ">=", "<="
                    )
                )

        if not valid:
            raise ValidationError(
                _(
                    "Dynamic expression is incompatible "
                    "with field %s or its operator."
                ) % path
            )

    def _encode_transfer_domain(self):

        self.ensure_one()

        tree = ast.parse(
            self.domain or "[]",
            mode="eval",
        ).body

        if not isinstance(tree, ast.List):
            raise ValidationError(
                _("Expected a domain list.")
            )

        result = []

        for node in tree.elts:

            if (
                isinstance(node, ast.Constant)
                and node.value in ("&", "|", "!")
            ):
                result.append(node.value)
                continue

            if (
                not isinstance(node, (ast.List, ast.Tuple))
                or len(node.elts) != 3
            ):
                raise ValidationError(
                    _("Unsupported domain condition.")
                )

            path = ast.literal_eval(node.elts[0])
            operator = ast.literal_eval(node.elts[1])

            info = self._get_transfer_field(path)

            item = {
                "field": path,
                "operator": operator,
                "field_type": info["type"],
            }

            dynamic = self._transfer_dynamic_expression(
                node.elts[2]
            )

            if dynamic:

                self._validate_transfer_expression(
                    path,
                    operator,
                    info,
                    dynamic,
                )

                if info["type"] == "many2one":
                    item["relation"] = info["relation"]

                item.update({
                    "kind": "expression",
                    "value": dynamic,
                })

                result.append(item)
                continue

            value = ast.literal_eval(node.elts[2])

            if info["type"] == "many2one":

                relation = info["relation"]
                item["relation"] = relation

                if operator not in (
                    "=", "!=", "in", "not in"
                ):
                    raise ValidationError(
                        _("Unsupported relational operator.")
                    )

                if operator in ("in", "not in"):

                    if not isinstance(value, (list, tuple)):
                        raise ValidationError(
                            _("Expected a list of record IDs.")
                        )

                    item.update({
                        "kind": "external_ids",
                        "value": [
                            self._export_external_id(
                                relation, record_id
                            )
                            for record_id in value
                        ],
                    })

                elif value is False:

                    item.update({
                        "kind": "literal",
                        "value": False,
                    })

                else:

                    item.update({
                        "kind": "external_id",
                        "value": self._export_external_id(
                            relation, value
                        ),
                    })

            elif (
                path != "id"
                and info["type"] in (
                    "char", "text", "selection",
                    "boolean", "integer", "float",
                    "date", "datetime",
                )
            ):
                item.update({
                    "kind": "literal",
                    "value": value,
                })

            else:
                raise ValidationError(
                    _("Unsupported portable field: %s")
                    % path
                )

            result.append(item)

        return result

    def _decode_transfer_domain(self, conditions):

        self.ensure_one()

        if not isinstance(conditions, list):
            raise ValidationError(
                _("Invalid conditions.")
            )

        result = []

        for item in conditions:

            if isinstance(item, str):

                if item not in ("&", "|", "!"):
                    raise ValidationError(
                        _("Invalid logical operator.")
                    )

                result.append(repr(item))
                continue

            if not isinstance(item, dict):
                raise ValidationError(
                    _("Invalid transfer condition.")
                )

            path = item["field"]
            operator = item["operator"]
            kind = item["kind"]
            value = item["value"]

            info = self._get_transfer_field(path)

            if info["type"] != item["field_type"]:
                raise ValidationError(
                    _("Field type mismatch: %s") % path
                )

            if not isinstance(operator, str):
                raise ValidationError(
                    _("Invalid condition operator.")
                )

            if kind == "expression":

                node = ast.parse(
                    value, mode="eval"
                ).body

                expression = (
                    self._transfer_dynamic_expression(node)
                )

                if not expression:
                    raise ValidationError(
                        _("Unsupported dynamic expression.")
                    )

                self._validate_transfer_expression(
                    path,
                    operator,
                    info,
                    expression,
                )

                if (
                        info["type"] == "many2one"
                        and item.get("relation") is not None
                        and item["relation"] != info["relation"]
                ):
                    raise ValidationError(
                        _("Relational model mismatch.")
                    )

                value_repr = expression

            elif kind in ("external_id", "external_ids"):

                if (
                    info["type"] != "many2one"
                    or info["relation"] != item.get("relation")
                ):
                    raise ValidationError(
                        _("Relational model mismatch.")
                    )

                relation = info["relation"]

                if kind == "external_ids":

                    if (
                        operator not in ("in", "not in")
                        or not isinstance(value, list)
                    ):
                        raise ValidationError(
                            _("Invalid relational list.")
                        )

                    value = [
                        self._import_external_id(
                            relation, external_id
                        )
                        for external_id in value
                    ]

                else:

                    if operator not in ("=", "!="):
                        raise ValidationError(
                            _("Invalid relational operator.")
                        )

                    value = self._import_external_id(
                        relation, value
                    )

                value_repr = repr(value)

            elif kind == "literal":

                if info["type"] == "many2one":

                    if (
                        value is not False
                        or operator not in ("=", "!=")
                    ):
                        raise ValidationError(
                            _("Raw relational IDs are not portable.")
                        )

                elif (
                    path == "id"
                    or info["type"] not in (
                        "char", "text", "selection",
                        "boolean", "integer", "float",
                        "date", "datetime",
                    )
                ):
                    raise ValidationError(
                        _("Unsupported portable field.")
                    )

                value_repr = repr(value)

            else:
                raise ValidationError(
                    _("Unsupported transfer value.")
                )

            result.append(
                f"({path!r}, {operator!r}, {value_repr})"
            )

        return "[" + ", ".join(result) + "]"

    def action_export_json(self):

        self.ensure_one()
        self.check_access("write")

        if not self._is_domain_manager():
            raise ValidationError(
                _("Administrator access required.")
            )

        try:
            conditions = self._encode_transfer_domain()

        except (
            SyntaxError, ValueError, TypeError,
            KeyError, RecursionError,
        ) as exc:
            raise ValidationError(
                _("Unsupported transfer domain.")
            ) from exc

        self.transfer_json = json.dumps({
            "version": 2,
            "model": self.model_name,
            "conditions": conditions,
        }, indent=2)

    def action_import_json(self):

        self.ensure_one()
        self.check_access("write")

        if not self._is_domain_manager():
            raise ValidationError(
                _("Administrator access required.")
            )

        try:
            if len(self.transfer_json or "") > 100000:
                raise ValueError("Payload too large")

            data = json.loads(
                self.transfer_json or ""
            )

            if not isinstance(data, dict):
                raise ValueError("Invalid payload")

            if data.get("version") == 1:
                return super().action_import_json()

            if (
                data.get("version") != 2
                or data.get("model") != self.model_name
            ):
                raise ValueError("Model or format mismatch")

            domain = self._decode_transfer_domain(
                data["conditions"]
            )

        except (
            SyntaxError, ValueError, TypeError,
            KeyError, RecursionError,
        ) as exc:
            raise ValidationError(
                _("Invalid or unsupported transfer JSON.")
            ) from exc

        self.write({
            "domain": domain,
        })
