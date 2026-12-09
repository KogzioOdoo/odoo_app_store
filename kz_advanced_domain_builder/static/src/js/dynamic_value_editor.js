/** @odoo-module **/

import { Component } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { expression } from "@web/core/tree_editor/condition_tree";

export class DynamicValueEditor extends Component {
    static template =
        "kz_advanced_domain_builder.DynamicValueEditor";

    static props = [
        "value",
        "update",
        "relation",
        "operator",
        "nativeComponent",
        "nativeProps",
    ];

    get isListOperator() {
        return ["in", "not in"].includes(
            this.props.operator
        );
    }

    get options() {
        const options = [];

        if (this.props.relation === "res.users") {
            options.push({
                label: _t("Current User"),
                value: this.isListOperator
                    ? "[uid]"
                    : "uid",
            });
            if (this.isListOperator) {
                options.push(
                    {
                        label: _t("Direct Subordinates"),
                        value: "direct_subordinate_user_ids",
                    },
                    {
                        label: _t("My Hierarchy"),
                        value: "hierarchy_user_ids",
                    }
                );
            }
        }

        if (this.props.relation === "res.company") {
            options.push({
                label: _t("Active Company"),
                value: this.isListOperator
                    ? "[allowed_company_ids[0]]"
                    : "allowed_company_ids[0]",
            });

            if (this.isListOperator) {
                options.push({
                    label: _t("Enabled Companies"),
                    value: "allowed_company_ids",
                });
            }
        }

        return options;
    }

    get selectedOption() {
        const value = this.props.value;

        let expressionValue = value?._expr;

        if (
            Array.isArray(value) &&
            value.length === 1 &&
            value[0]?._expr
        ) {
            expressionValue = `[${value[0]._expr}]`;
        }

        return this.options.find(
            (option) => option.value === expressionValue
        );
    }

    get selectedValue() {
        return this.selectedOption?.value || "";
    }

    onSelect(ev) {
        const value = ev.target.value;

        if (value === "[uid]") {
            this.props.update([
                expression("uid"),
            ]);

        } else if (
            value === "[allowed_company_ids[0]]"
        ) {
            this.props.update([
                expression("allowed_company_ids[0]"),
            ]);

        } else if (value) {
            this.props.update(expression(value));

        } else {
            this.props.update(
                this.isListOperator ? [] : false
            );
        }
    }
}
