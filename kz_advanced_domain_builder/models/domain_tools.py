import ast
import json
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class DomainTools(models.Model):
    _inherit = 'domain.configuration'

    condition_count = fields.Integer(
        compute='_compute_domain_summary'
    )

    domain_explanation = fields.Text(
        compute='_compute_domain_summary'
    )

    include_archived = fields.Boolean(
        help='Include archived records when opening '
             'matching records from this configuration.'
    )

    hide_include_archived = fields.Boolean(
        compute='_compute_hide_include_archived'
    )

    @api.depends('domain', 'model_name')
    def _compute_hide_include_archived(self):
        for rec in self:
            rec.hide_include_archived = False

            if not rec.model_name or rec.model_name not in rec.env:
                continue

            active_field = rec.env[rec.model_name]._active_name

            if not active_field:
                continue

            try:
                tree = ast.parse(
                    rec.domain or '[]',
                    mode='eval'
                ).body

            except (
                SyntaxError,
                ValueError,
                TypeError,
                RecursionError
            ):
                continue

            if not isinstance(tree, ast.List):
                continue

            rec.hide_include_archived = any(
                isinstance(node, (ast.List, ast.Tuple))
                and len(node.elts) == 3
                and isinstance(node.elts[0], ast.Constant)
                and node.elts[0].value == active_field
                for node in tree.elts
            )

    transfer_json = fields.Text(
        copy=False,
        groups='base.group_system,kz_advanced_domain_builder.group_domain_manager',
        help='Import or export supported domain conditions. '
             'Relational records require matching External IDs '
             'in the destination database.'
    )

    @api.depends('domain', 'model_id')
    @api.depends_context('lang', 'uid', 'company')
    def _compute_domain_summary(self):
        for rec in self:
            rec.condition_count = 0
            rec.domain_explanation = False

            try:
                tree = ast.parse(
                    rec.domain or '[]',
                    mode='eval'
                ).body

                if not isinstance(tree, ast.List):
                    raise ValueError('Expected domain list')

                if not tree.elts:
                    rec.domain_explanation = _(
                        'All accessible records'
                    )
                    continue

                if not rec.model_name:
                    continue

                tokens = iter(tree.elts)
                groups = []

                while True:
                    token = next(tokens, None)

                    if token is None:
                        break

                    groups.append(
                        rec._parse_summary_node(
                            token, tokens
                        )
                    )

                if len(groups) == 1:
                    root = groups[0]
                else:
                    root = ('&', groups)

                rec.condition_count = (
                    rec._count_summary_conditions(root)
                )

                rec.domain_explanation = '\n'.join(
                    rec._format_summary_node(root)
                )

            except (
                    SyntaxError,
                    ValueError,
                    TypeError,
                    StopIteration,
                    RecursionError,
            ):
                rec.domain_explanation = _(
                    'Invalid domain expression'
                )

    def _parse_summary_node(self, token, tokens):

        if isinstance(token, ast.Constant):

            operator = token.value

            if operator in ('&', '|'):
                left = self._parse_summary_node(
                    next(tokens), tokens
                )

                right = self._parse_summary_node(
                    next(tokens), tokens
                )

                return (operator, [left, right])

            if operator == '!':
                child = self._parse_summary_node(
                    next(tokens), tokens
                )

                return ('!', [child])

        if (
                isinstance(token, (ast.List, ast.Tuple))
                and len(token.elts) == 3
        ):
            return ('condition', token.elts)

        raise ValueError('Invalid domain condition')

    def _count_summary_conditions(self, node):

        operator, children = node

        if operator == 'condition':
            return 1

        return sum(
            self._count_summary_conditions(child)
            for child in children
        )

    def _get_summary_field(self, path):

        if not isinstance(path, str):
            return str(path), {}

        model = self.env[self.model_name]
        labels = []
        field_info = {}

        for index, part in enumerate(path.split('.')):

            if not model.has_access('read'):
                return path, {}

            field_info = model.fields_get([part]).get(
                part, {}
            )

            if not field_info:
                return path, {}

            labels.append(
                field_info.get('string', part)
            )

            if index < len(path.split('.')) - 1:

                relation = field_info.get('relation')

                if not relation:
                    return path, {}

                model = self.env[relation]

        return ' / '.join(labels), field_info

    def _format_summary_value(self, node, field_info):

        dynamic_labels = {
            'uid': _('Current User'),
            '[uid]': _('Current User'),
            'company_id': _('Active Company'),
            'allowed_company_ids[0]': _(
                'Active Company'
            ),
            '[allowed_company_ids[0]]': _(
                'Active Company'
            ),
            'allowed_company_ids': _(
                'Enabled Companies'
            ),
            'hierarchy_user_ids': _('My Hierarchy'),
            'direct_subordinate_user_ids': _(
                'Direct Subordinates'
            ),
            'last_quarter_start': _(
                'Start of Last Quarter'
            ),
            'this_quarter_start': _(
                'Start of This Quarter'
            ),
            'next_quarter_start': _(
                'Start of Next Quarter'
            ),
            'following_quarter_start': _(
                'Start of Following Quarter'
            ),
            'last_quarter_start_utc': _(
                'Start of Last Quarter (Timezone Adjusted)'
            ),
            'this_quarter_start_utc': _(
                'Start of This Quarter (Timezone Adjusted)'
            ),
            'next_quarter_start_utc': _(
                'Start of Next Quarter (Timezone Adjusted)'
            ),
            'following_quarter_start_utc': _(
                'Start of Following Quarter (Timezone Adjusted)'
            ),
        }

        expression = ast.unparse(node)

        if expression in dynamic_labels:
            return dynamic_labels[expression]

        try:
            value = ast.literal_eval(node)

        except (ValueError, TypeError):
            return expression

        if value is True:
            return _('Yes')

        if value is False:
            if field_info.get('type') == 'boolean':
                return _('No')
            return _('Not Set')

        if value is None:
            return _('Not Set')

        if field_info.get('type') == 'selection':

            selection = dict(
                field_info.get('selection') or []
            )

            if isinstance(value, (list, tuple)):
                return ', '.join(
                    str(selection.get(item, item))
                    for item in value
                )

            return str(selection.get(value, value))

        if isinstance(value, (list, tuple)):
            return ', '.join(
                str(item) for item in value
            )

        date_labels = {
            'today': _('Today'),
            'today -1d': _('Yesterday'),
            'today +1d': _('Tomorrow'),
            'today =1d': _('Start of This Month'),
            'today =1d +1m': _(
                'Start of Next Month'
            ),
            'today =week_start': _(
                'Start of This Week'
            ),
            'today =1m =1d': _(
                'Start of This Year'
            ),
        }

        if (
                field_info.get('type') in (
                'date', 'datetime'
        )
                and isinstance(value, str)
        ):
            return date_labels.get(value, value)

        return str(value)

    def _format_summary_node(self, node, level=0):

        operator, children = node
        indent = '    ' * level

        if operator == 'condition':

            path_node, operator_node, value_node = (
                children
            )

            path = ast.literal_eval(path_node)
            condition_operator = ast.literal_eval(
                operator_node
            )

            field_label, field_info = (
                self._get_summary_field(path)
            )

            operator_labels = {
                '=': _('is'),
                '!=': _('is not'),
                '>': _('is greater than'),
                '<': _('is less than'),
                '>=': _('is greater than or equal to'),
                '<=': _('is less than or equal to'),
                'in': _('is any of'),
                'not in': _('is none of'),
                'ilike': _('contains'),
                'not ilike': _('does not contain'),
                'like': _('matches pattern'),
                'not like': _('does not match pattern'),
                '=like': _('matches pattern exactly'),
                '=ilike': _('matches pattern exactly'),
                '=?': _('is unset or equals'),
                'child_of': _('is a descendant of'),
                'parent_of': _('is an ancestor of'),
                'any': _('has a related record matching'),
                'not any': _(
                    'has no related record matching'
                ),
            }

            operator_label = operator_labels.get(
                condition_operator,
                condition_operator
            )

            if field_info.get('type') in (
                    'date', 'datetime'
            ):
                date_operators = {
                    '>': _('is after'),
                    '<': _('is before'),
                    '>=': _('is on or after'),
                    '<=': _('is on or before'),
                }

                operator_label = date_operators.get(
                    condition_operator,
                    operator_label
                )

            value_label = self._format_summary_value(
                value_node,
                field_info
            )

            return [
                f'{indent}• {field_label} '
                f'{operator_label} {value_label}'
            ]

        headings = {
            '&': _('Match all of the following:'),
            '|': _('Match any of the following:'),
            '!': _('Exclude the following:'),
        }

        lines = [
            f'{indent}{headings[operator]}'
        ]

        for child in children:
            lines.extend(
                self._format_summary_node(
                    child, level + 1
                )
            )

        return lines

    def action_open_matches(self):
        self.ensure_one()
        self.check_access('read')

        model = self.env[self.model_name]
        model.check_access('read')

        domain = self._evaluate_domain(self.domain)

        return {
            'type': 'ir.actions.act_window',
            'name': _('Matching Records'),
            'res_model': self.model_name,
            'view_mode': 'list,form',
            'domain': domain,
            'context': {
                'active_test': not self.include_archived
            },
            'target': 'current',
        }

    def _portable_domain(self, text):
        self.ensure_one()

        tree = ast.parse(
            text,
            mode='eval'
        ).body

        if not isinstance(tree, ast.List):
            raise ValidationError(
                _('Expected a domain list.')
            )

        model = self.env[self.model_name]
        model.check_access('read')

        for node in tree.elts:

            if (
                isinstance(node, ast.Constant)
                and node.value in ('&', '|', '!')
            ):
                continue

            if (
                not isinstance(node, (ast.List, ast.Tuple))
                or len(node.elts) != 3
            ):
                raise ValidationError(
                    _('Unsupported portable condition.')
                )

            path = ast.literal_eval(node.elts[0])

            if (
                not isinstance(path, str)
                or '.' in path
                or path == 'id'
            ):
                raise ValidationError(
                    _('Relational paths and IDs '
                      'require explicit mapping.')
                )

            field = model._fields.get(path)

            if (
                not field
                or path not in model.fields_get([path])
                or field.type not in (
                    'char',
                    'text',
                    'selection',
                    'boolean',
                    'integer',
                    'float',
                    'monetary',
                    'date',
                    'datetime',
                )
            ):
                raise ValidationError(
                    _('Only accessible scalar fields '
                      'are portable.')
                )

            ast.literal_eval(node.elts[2])

        return text

    def action_export_json(self):
        self.ensure_one()
        self.check_access('write')

        if not self._is_domain_manager():
            raise ValidationError(
                _('Administrator access required.')
            )

        try:
            domain = self._portable_domain(self.domain)

        except (
            SyntaxError,
            ValueError,
            TypeError,
            RecursionError,
        ) as exc:
            raise ValidationError(
                _('Unsupported portable domain.')
            ) from exc

        self.transfer_json = json.dumps({
            'version': 1,
            'model': self.model_name,
            'domain': domain,
        }, indent=2)

    def action_import_json(self):
        self.ensure_one()
        self.check_access('write')

        if not self._is_domain_manager():
            raise ValidationError(
                _('Administrator access required.')
            )

        try:
            if len(self.transfer_json or '') > 100000:
                raise ValueError('Payload too large')

            data = json.loads(self.transfer_json or '')

            if (
                not isinstance(data, dict)
                or data.get('version') != 1
                or data.get('model') != self.model_name
            ):
                raise ValueError('Model or format mismatch')

            domain = self._portable_domain(data['domain'])

        except (
            SyntaxError,
            ValueError,
            TypeError,
            KeyError,
            RecursionError,
        ) as exc:
            raise ValidationError(
                _('Invalid or unsupported transfer JSON.')
            ) from exc

        self.write({'domain': domain})
