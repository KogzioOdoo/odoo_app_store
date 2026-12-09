/** @odoo-module **/

import { InRange } from "@web/core/tree_editor/tree_editor_components";

import {
    ADVANCED_DATE_PERIODS,
    CUSTOM_DATE_PERIODS,
} from "./advanced_date_periods";

export class AdvancedDateEditor extends InRange {

    static template =
        "kz_advanced_domain_builder.AdvancedDateEditor";

    get periodOptions() {
        return [
            ...InRange.options.filter(
                ([key]) => key !== "custom range"
            ),
            ...ADVANCED_DATE_PERIODS,
            ...InRange.options.filter(
                ([key]) => key === "custom range"
            ),
        ];
    }

    get periodEditorInfo() {
        const info = this.props.valueTypeEditorInfo;

        return {
            ...info,
            extractProps: (params) => ({
                ...info.extractProps(params),
                options: this.periodOptions,
            }),
            isSupported: (value) =>
                this.periodOptions.some(
                    ([key]) => key === value
                ),
        };
    }

    get isCustomPeriod() {
        return CUSTOM_DATE_PERIODS.includes(
            this.props.value[1]
        );
    }

    get periodAmount() {
        return this.props.value[2] || 1;
    }

    updateValueType(period) {
        if (CUSTOM_DATE_PERIODS.includes(period)) {
            return this.props.update([
                this.props.value[0],
                period,
                1,
                false,
            ]);
        }

        return super.updateValueType(period);
    }

    updateAmount(ev) {
        const amount = Number(ev.target.value);

        if (
            !Number.isInteger(amount) ||
            amount < 1 ||
            amount > 365
        ) {
            ev.target.value = this.periodAmount;
            return;
        }

        return this.props.update([
            this.props.value[0],
            this.props.value[1],
            amount,
            false,
        ]);
    }
}
