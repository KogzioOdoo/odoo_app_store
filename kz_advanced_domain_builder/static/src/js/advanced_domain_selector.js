/** @odoo-module **/

import { DomainSelector } from "@web/core/domain_selector/domain_selector";
import { getDomainDisplayedOperators } from "@web/core/domain_selector/domain_selector_operator_editor";
import { getOperatorEditorInfo } from "@web/core/tree_editor/tree_editor_operator_editor";
import { AdvancedTreeEditor } from "./advanced_tree_editor";

export class AdvancedDomainSelector extends DomainSelector {

    static components = {
        ...DomainSelector.components,
        TreeEditor: AdvancedTreeEditor,
    };

    getShowArchivedCheckBox(hasActiveField, props) {
        return false;
    }
    getOperatorEditorInfo(fieldDef) {

        const operators = [
            ...getDomainDisplayedOperators(fieldDef),
        ];

        if (fieldDef?.type === "char") {

            for (const operator of ["in", "not in"]) {

                if (!operators.includes(operator)) {
                    operators.push(operator);
                }

            }

        }

        return getOperatorEditorInfo(
            operators,
            fieldDef
        );
    }
}
