/** @odoo-module **/

import { TreeEditor } from "@web/core/tree_editor/tree_editor";
import { Input } from "@web/core/tree_editor/tree_editor_components";
import { cloneTree, connector, TRUE_TREE } from "@web/core/tree_editor/condition_tree";
import { shallowEqual } from "@web/core/utils/objects";
import { SmartValueEditor, SmartMultiValueEditor } from "./smart_value_editor";
import { AdvancedDateEditor } from "./advanced_date_editor";
import { expandAdvancedDateRanges, restoreAdvancedDateRanges, areAdvancedTreesEquivalent } from "./advanced_date_conversion";
import { DynamicValueEditor } from "./dynamic_value_editor";

export class AdvancedTreeEditor extends TreeEditor {

    async onPropsUpdated(props) {

        if (props.readonly) {
            this.tree = null;
            this.previousTree = null;
            return super.onPropsUpdated(props);
        }

        const previousTree = this.tree;

        let tree = cloneTree(props.tree);

        const getFieldDef = await this.treeProcessor.makeGetFieldDef(props.resModel, tree);

        tree = restoreAdvancedDateRanges(tree, getFieldDef);

        if (shallowEqual(tree, TRUE_TREE)) {
            tree = connector(props.defaultConnector);
        } else if (tree.type !== "connector") {
            tree = connector(props.defaultConnector, [tree]);
        }

        this.tree = tree;

        if (previousTree && areAdvancedTreesEquivalent(tree, previousTree)
        ) {
            this.tree = previousTree;
        }

        this.previousTree = null;

        await this.prepareInfo(props);
    }

    async updateNode(node, operation) {

        const previousNode = cloneTree(node);

        await operation();

        if (
            areAdvancedTreesEquivalent(
                node,
                previousNode
            )
        ) {
            await this.prepareInfo(this.props);
            this.render();
        }

        this.notifyChanges();
    }

    notifyChanges() {
        this.props.update(
            expandAdvancedDateRanges(this.tree)
        );
    }

    getValueEditorInfo(node) {

        const info = super.getValueEditorInfo(node);

        const fieldDef = this.getFieldDef(node.path);

        if (this.props.readonly) {
            return info;
        }

        const relation = fieldDef?.relation;

        const supportsDynamicValue =
            fieldDef?.type === "many2one" &&
            (
                (
                    relation === "res.users" &&
                    ["=", "!=", "in", "not in"].includes(node.operator)
                ) ||
                (
                    relation === "res.company" &&
                    ["=", "!=", "in", "not in"].includes(
                        node.operator
                    )
                )
            );

        if (supportsDynamicValue) {

            const isListOperator = ["in", "not in"].includes(
                node.operator
            );

            const supportedExpressions =
                relation === "res.users"
                    ? isListOperator
                        ? [
                            "[uid]",
                            "direct_subordinate_user_ids",
                            "hierarchy_user_ids",
                        ]
                        : ["uid"]
                    : isListOperator
                        ? [
                            "allowed_company_ids",
                            "[allowed_company_ids[0]]",
                        ]
                        : ["allowed_company_ids[0]"];

            const getExpressionValue = (value) => {

                if (
                    Array.isArray(value) &&
                    value.length === 1 &&
                    value[0]?._expr
                ) {
                    return `[${value[0]._expr}]`;
                }

                return value?._expr;
            };

            const isDynamicValue = (value) =>
                supportedExpressions.includes(
                    getExpressionValue(value)
                );

            return {
                ...info,

                component: DynamicValueEditor,

                isSupported: (value) =>
                    isDynamicValue(value) ||
                    info.isSupported(value),

                extractProps: (params) => ({
                    value: params.value,
                    update: params.update,
                    relation: relation,
                    operator: node.operator,
                    nativeComponent: info.component,

                    nativeProps: isDynamicValue(params.value)
                        ? {}
                        : info.extractProps(params),
                }),
            };
        }

        // Advanced Date Filters
        if (
            ["date", "datetime"].includes(fieldDef?.type) &&
            node.operator === "in range" &&
            typeof node.path === "string" &&
            !node.path.includes(".") &&
            !fieldDef.is_property &&
            !this.props.isSubTree
        ) {
            return {
                ...info,
                component: AdvancedDateEditor,
                isSupported: (value) =>
                    Array.isArray(value) &&
                    value.length === 4 &&
                    value[0] === fieldDef.type,
            };
        }

        // Smart Char Value Suggestions
        if (
            fieldDef?.type !== "char" ||
            typeof node.path !== "string"
        ) {
            return info;
        }

        if (["in", "not in"].includes(node.operator)) {
            return {
                ...info,
                component: SmartMultiValueEditor,

                extractProps: ({ value, update }) => ({
                    value: Array.isArray(value) ? value : [],
                    update,
                    resModel: this.props.resModel,
                    fieldPath: node.path,
                }),
            };
        }

        if (info.component === Input) {
            return {
                ...info,
                component: SmartValueEditor,

                extractProps: (params) => ({
                    ...info.extractProps(params),
                    resModel: this.props.resModel,
                    fieldPath: node.path,
                }),
            };
        }

        return info;
    }
}

AdvancedTreeEditor.components = {
    ...TreeEditor.components,
    TreeEditor: AdvancedTreeEditor,
};
