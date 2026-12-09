/** @odoo-module **/

import {
    DomainField,
    domainField,
} from "@web/views/fields/domain/domain_field";

import { Domain } from "@web/core/domain";
import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";
import { user } from "@web/core/user";

import { AdvancedDomainSelector } from "./advanced_domain_selector";

const { DateTime } = luxon;


export class AdvancedDomainField extends DomainField {

    static template =
        "kz_advanced_domain_builder.AdvancedDomainField";

    static components = {
        ...DomainField.components,
        DomainSelector: AdvancedDomainSelector,
    };

    setup() {

        this.hierarchyContexts = new Map();
        this.hierarchyRequests = new Map();

        super.setup();
    }

    requiresHierarchy(props = this.props) {

        if (!this.allowExpressions(props)) {
            return false;
        }

        const domain = this.getDomain(props);

        return /\b(hierarchy_user_ids|direct_subordinate_user_ids|hierarchy_available)\b/.test(
            domain
        );
    }

    getHierarchyRequestContext(props = this.props) {

        return {
            ...user.context,
            ...(super.getContext(props) || {}),
        };
    }

    getHierarchyKey(props = this.props) {

        return JSON.stringify(
            this.getHierarchyRequestContext(props)
        );
    }

    async loadHierarchyContext(props = this.props) {

        if (!this.requiresHierarchy(props)) {
            return;
        }

        const context =
            this.getHierarchyRequestContext(props);

        const key = JSON.stringify(context);

        if (!this.hierarchyRequests.has(key)) {

            this.hierarchyContexts.delete(key);

            const request = this.orm.call(
                "domain.configuration",
                "get_hierarchy_variables",
                [],
                { context }
            ).then((result) => {

                if (!result.hierarchy_available) {
                    throw new Error(
                        "Hierarchy filters are unavailable."
                    );
                }

                this.hierarchyContexts.set(
                    key,
                    result
                );

            }).finally(() => {

                this.hierarchyRequests.delete(key);

            });

            this.hierarchyRequests.set(key, request);
        }

        await this.hierarchyRequests.get(key);
    }

    getContext(props = this.props) {

        const context = super.getContext(props) || {};

        const timezone =
            context.tz ||
            user.context.tz ||
            "UTC";

        let today = DateTime.now().setZone(timezone);

        if (!today.isValid) {
            today = DateTime.utc();
        }

        const quarterStart = today.startOf("quarter");

        const boundaries = {
            last_quarter_start:
                quarterStart.minus({ months: 3 }),

            this_quarter_start:
                quarterStart,

            next_quarter_start:
                quarterStart.plus({ months: 3 }),

            following_quarter_start:
                quarterStart.plus({ months: 6 }),
        };

        const dateContext = {};

        for (const [key, boundary] of Object.entries(
            boundaries
        )) {

            dateContext[key] = boundary.toISODate();

            dateContext[`${key}_utc`] = boundary
                .toUTC()
                .toFormat("yyyy-MM-dd HH:mm:ss");
        }

        const hierarchyContext =
            this.requiresHierarchy(props)
                ? this.hierarchyContexts.get(
                    this.getHierarchyKey(props)
                ) || {}
                : {};

        return {
            ...context,
            ...hierarchyContext,
            ...dateContext,
        };
    }

    getEvaluatedDomain(props = this.props) {

        if (!this.allowExpressions(props)) {
            return super.getEvaluatedDomain(props);
        }

        try {

            return new Domain(
                this.getDomain(props)
            ).toList(this.getContext(props));

        } catch (error) {

            return super.getEvaluatedDomain(props);
        }
    }

    async checkProps(props = this.props) {

        try {

            await this.loadHierarchyContext(props);

        } catch (error) {

            this.updateState({
                isValid: false,
                recordCount: 0,
                hasLimitedCount: false,
            });

            return;
        }

        return super.checkProps(props);
    }

    async quickValidityCheck(props = this.props) {

        try {

            await this.loadHierarchyContext(props);

        } catch (error) {

            return false;
        }

        return super.quickValidityCheck(props);
    }

    async onButtonClick() {

        try {

            await this.loadHierarchyContext();

        } catch (error) {

            this.notification.add(
                _t(
                    "Hierarchy filters are unavailable. Check employee configuration and access permissions."
                ),
                { type: "warning" }
            );

            return;
        }

        return super.onButtonClick();
    }
}


export const advancedDomainField = {
    ...domainField,
    component: AdvancedDomainField,
    displayName: _t("Advanced Domain"),
};


registry.category("fields").add(
    "advanced_domain",
    advancedDomainField
);
