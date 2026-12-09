/** @odoo-module **/

import { _t } from "@web/core/l10n/translation";

export const ADVANCED_DATE_PERIODS = [
    ["yesterday", _t("Yesterday")],
    ["tomorrow", _t("Tomorrow")],
    ["this month", _t("This Month")],
    ["next month", _t("Next Month")],
    ["this year", _t("This Year")],
    ["last year", _t("Last Year")],
    ["next year", _t("Next Year")],
    ["last 90 days", _t("Last 90 Days")],
    ["last 365 days", _t("Last 365 Days")],
    ["last n days", _t("Last N Days")],
    ["next n days", _t("Next N Days")],
    ["last n weeks", _t("Last N Weeks")],
    ["next n weeks", _t("Next N Weeks")],
    ["last n months", _t("Last N Months")],
    ["next n months", _t("Next N Months")],
    ["this week", _t("This Week")],
    ["last week", _t("Last Week")],
    ["next week", _t("Next Week")],
    ["this quarter", _t("This Quarter")],
    ["last quarter", _t("Last Quarter")],
    ["next quarter", _t("Next Quarter")],

];

export const FIXED_DATE_BOUNDS = [
    ["yesterday", "today -1d", "today"],
    ["tomorrow", "today +1d", "today +2d"],
    ["this month", "today =1d", "today =1d +1m"],
    ["next month", "today =1d +1m", "today =1d +2m"],
    ["this year", "today =1m =1d", "today =1m =1d +12m"],
    ["last year", "today =1m =1d -12m", "today =1m =1d"],
    ["next year", "today =1m =1d +12m", "today =1m =1d +24m"],
    ["last 90 days", "today -90d", "today"],
    ["last 365 days", "today -365d", "today"],
    ["this week", "today =week_start", "today =week_start +1w"],
    ["last week", "today =week_start -1w", "today =week_start"],
    ["next week", "today =week_start +1w", "today =week_start +2w"],
];

export const CUSTOM_DATE_PERIODS = [
    "last n days",
    "next n days",
    "last n weeks",
    "next n weeks",
    "last n months",
    "next n months",
];

export const QUARTER_DATE_PERIODS = [
    "this quarter",
    "last quarter",
    "next quarter",
];

export function getDatePeriodBounds(period, amount = 1) {
    const fixed = FIXED_DATE_BOUNDS.find(
        ([key]) => key === period
    );

    if (fixed) {
        return fixed.slice(1);
    }

    const n = Number(amount);

    if (!Number.isInteger(n) || n < 1 || n > 365) {
        return null;
    }

    switch (period) {
        case "last n days":
            return [`today -${n}d`, "today"];

        case "next n days":
            return ["today +1d", `today +${n + 1}d`];

        case "last n weeks":
            return [`today -${n * 7}d`, "today"];

        case "next n weeks":
            return ["today +1d", `today +${n * 7 + 1}d`];

        case "last n months":
            return [`today -${n}m`, "today"];

        case "next n months":
            return ["today", `today +${n}m`];

        default:
            return null;
    }
}
