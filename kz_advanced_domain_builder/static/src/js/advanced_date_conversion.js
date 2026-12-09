/** @odoo-module **/

import {
    condition,
    connector,
    isTree,
} from "@web/core/tree_editor/condition_tree";

import {
    areEquivalentTrees,
} from "@web/core/tree_editor/virtual_operators";

import {
    FIXED_DATE_BOUNDS,
    CUSTOM_DATE_PERIODS,
    getDatePeriodBounds,
} from "./advanced_date_periods";

import { expression } from "@web/core/tree_editor/condition_tree";

// Convert advanced periods into standard Odoo conditions.

const QUARTER_BOUNDS = {
    "this quarter": [
        "this_quarter_start",
        "next_quarter_start",
    ],
    "last quarter": [
        "last_quarter_start",
        "this_quarter_start",
    ],
    "next quarter": [
        "next_quarter_start",
        "following_quarter_start",
    ],
};

export function expandAdvancedDateRanges(tree) {

    if (!tree) {
        return tree;
    }

    if (tree.type === "connector") {
        return {
            ...tree,
            children: tree.children.map(
                expandAdvancedDateRanges
            ),
        };
    }

    if (tree.type !== "condition") {
        return tree;
    }

    if (isTree(tree.value)) {
        return {
            ...tree,
            value: expandAdvancedDateRanges(tree.value),
        };
    }

    if (tree.operator !== "in range") {
        return tree;
    }

    const [fieldType, period, amount] = tree.value;

    const quarterBounds = QUARTER_BOUNDS[period];

    const bounds = quarterBounds
        ? quarterBounds.map((value) =>
            expression(
                fieldType === "datetime"
                    ? `${value}_utc`
                    : value
            )
        )
        : getDatePeriodBounds(period, amount || 1);

    // Preserve native Odoo date periods.
    if (!bounds) {
        return tree;
    }

    const [start, end] = bounds;

    return {
        ...connector("&", [
            condition(
                tree.path,
                ">=",
                start,
                false,
                tree.isProperty
            ),
            condition(
                tree.path,
                "<",
                end,
                false,
                tree.isProperty
            ),
        ]),
        negate: tree.negate,
    };
}


// Compare trees without unsupported virtual periods.

export function areAdvancedTreesEquivalent(first, second) {
    return areEquivalentTrees(
        expandAdvancedDateRanges(first),
        expandAdvancedDateRanges(second)
    );
}


// Recognize saved fixed and configurable periods.

const PERIOD_LOOKUP = new Map();

function getPeriodKey(start, end) {
    return JSON.stringify([start, end]);
}

function initializePeriodLookup() {

    for (const [period, start, end] of FIXED_DATE_BOUNDS) {

        PERIOD_LOOKUP.set(
            getPeriodKey(start, end),
            [period, false]
        );
    }

    for (const period of CUSTOM_DATE_PERIODS) {

        for (let amount = 1; amount <= 365; amount++) {

            const bounds = getDatePeriodBounds(
                period,
                amount
            );

            if (!bounds) {
                continue;
            }

            const key = getPeriodKey(
                bounds[0],
                bounds[1]
            );

            if (!PERIOD_LOOKUP.has(key)) {

                PERIOD_LOOKUP.set(
                    key,
                    [period, amount]
                );
            }
        }
    }
}

initializePeriodLookup();

function recognizePeriod(start, end, fieldType) {

    for (const [period, bounds] of Object.entries(
        QUARTER_BOUNDS
    )) {

        const suffix =
            fieldType === "datetime" ? "_utc" : "";

        if (
            start?._expr === `${bounds[0]}${suffix}` &&
            end?._expr === `${bounds[1]}${suffix}`
        ) {
            return [period, false];
        }
    }

    return PERIOD_LOOKUP.get(
        getPeriodKey(start, end)
    ) || null;
}

// Restore a saved date range as a visual period.

function recognizePair(first, second, getFieldDef) {

    if (
        first?.type !== "condition" ||
        second?.type !== "condition" ||
        first.negate ||
        second.negate ||
        first.path !== second.path ||
        first.operator !== ">=" ||
        second.operator !== "<" ||
        typeof first.path !== "string" ||
        first.path.includes(".")
    ) {
        return null;
    }

    const fieldDef = getFieldDef(first.path);

    if (
        !["date", "datetime"].includes(fieldDef?.type) ||
        fieldDef.is_property
    ) {
        return null;
    }

    const period = recognizePeriod(
        first.value,
        second.value,
        fieldDef.type
    );

    if (!period) {
        return null;
    }

    const [periodName, amount] = period;

    return condition(
        first.path,
        "in range",
        [
            fieldDef.type,
            periodName,
            amount,
            false,
        ],
        false,
        first.isProperty
    );
}


// Restore advanced periods when reopening a domain.

export function restoreAdvancedDateRanges(
    tree,
    getFieldDef
) {

    if (!tree || tree.type !== "connector") {
        return tree;
    }

    const children = tree.children.map(
        (child) => restoreAdvancedDateRanges(
            child,
            getFieldDef
        )
    );

    if (tree.value !== "&" || tree.negate) {
        return {
            ...tree,
            children,
        };
    }

    const result = [];

    for (let i = 0; i < children.length; i++) {

        const restored = recognizePair(
            children[i],
            children[i + 1],
            getFieldDef
        );

        if (restored) {
            result.push(restored);
            i++;
        } else {
            result.push(children[i]);
        }
    }

    return {
        ...tree,
        children: result,
    };
}
