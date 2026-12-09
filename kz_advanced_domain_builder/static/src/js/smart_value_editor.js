/** @odoo-module **/

import {
    Component,
    useState,
    onWillUpdateProps,
    onWillDestroy,
} from "@odoo/owl";

import { Input } from "@web/core/tree_editor/tree_editor_components";
import { useService } from "@web/core/utils/hooks";


export class SmartValueEditor extends Input {

    static template =
        "kz_advanced_domain_builder.SmartValueEditor";

    static props = [
        ...Input.props,
        "resModel",
        "fieldPath",
    ];

    setup() {
        super.setup();

        this.orm = useService("orm");

        this.state = useState({
            inputValue: this.props.value || "",
            suggestions: [],
        });

        this.requestId = 0;
        this.searchTimer = null;

        onWillUpdateProps((nextProps) => {
            if (
                nextProps.value !== this.props.value ||
                nextProps.fieldPath !== this.props.fieldPath ||
                nextProps.resModel !== this.props.resModel
            ) {
                this.requestId++;
                clearTimeout(this.searchTimer);

                this.state.inputValue =
                    nextProps.value || "";

                this.state.suggestions = [];
            }
        });

        onWillDestroy(() => {
            clearTimeout(this.searchTimer);
            this.requestId++;
        });
    }

    onInput(ev) {
        const value = ev.target.value;

        this.state.inputValue = value;

        clearTimeout(this.searchTimer);

        const requestId = ++this.requestId;

        this.state.suggestions = [];

        if (value.trim().length < 2) {
            return;
        }

        this.searchTimer = setTimeout(() => {
            this.loadSuggestions(value, requestId);
        }, 300);
    }

    async loadSuggestions(value, requestId) {
        try {
            const suggestions = await this.orm.silent.call(
                "domain.configuration",
                "get_value_suggestions",
                [
                    this.props.resModel,
                    this.props.fieldPath,
                    value,
                ]
            );

            if (requestId === this.requestId) {
                this.state.suggestions = suggestions;
            }

        } catch {
            if (requestId === this.requestId) {
                this.state.suggestions = [];
            }
        }
    }

    onChange(ev) {
        this.requestId++;
        clearTimeout(this.searchTimer);

        this.state.inputValue = ev.target.value;
        this.state.suggestions = [];

        this.props.update(ev.target.value);
    }

    selectValue(value) {
        this.requestId++;
        clearTimeout(this.searchTimer);

        this.state.inputValue = value;
        this.state.suggestions = [];

        this.props.update(value);
    }
}


export class SmartMultiValueEditor extends Component {

    static template =
        "kz_advanced_domain_builder.SmartMultiValueEditor";

    static props = [
        "value",
        "update",
        "resModel",
        "fieldPath",
    ];

    setup() {

        this.orm = useService("orm");

        this.state = useState({
            inputValue: "",
            suggestions: [],
        });

        this.requestId = 0;
        this.searchTimer = null;

        onWillUpdateProps((nextProps) => {

            if (
                nextProps.fieldPath !== this.props.fieldPath ||
                nextProps.resModel !== this.props.resModel
            ) {
                this.clearSearch();
            }
        });

        onWillDestroy(() => {
            clearTimeout(this.searchTimer);
            this.requestId++;
        });
    }

    get values() {
        return Array.isArray(this.props.value)
            ? this.props.value
            : [];
    }

    clearSearch() {

        clearTimeout(this.searchTimer);

        this.requestId++;

        this.state.inputValue = "";
        this.state.suggestions = [];
    }

    onInput(ev) {

        const value = ev.target.value;

        this.state.inputValue = value;
        this.state.suggestions = [];

        clearTimeout(this.searchTimer);

        const requestId = ++this.requestId;

        if (value.trim().length < 2) {
            return;
        }

        this.searchTimer = setTimeout(() => {
            this.loadSuggestions(value, requestId);
        }, 300);
    }

    async loadSuggestions(value, requestId) {
        try {
            const suggestions = await this.orm.silent.call(
                "domain.configuration",
                "get_value_suggestions",
                [
                    this.props.resModel,
                    this.props.fieldPath,
                    value,
                ]
            );

            if (requestId === this.requestId) {
                this.state.suggestions = suggestions.filter(
                    (item) => !this.values.includes(item)
                );
            }

        } catch {
            if (requestId === this.requestId) {
                this.state.suggestions = [];
            }
        }
    }

    addValue(value) {

        const newValue = value.trim();

        if (!newValue) {
            return;
        }

        if (!this.values.includes(newValue)) {

            this.props.update([
                ...this.values,
                newValue,
            ]);
        }

        this.clearSearch();
    }

    removeValue(value) {

        this.props.update(
            this.values.filter(
                (item) => item !== value
            )
        );
    }

    onKeydown(ev) {

        if (ev.isComposing) {
            return;
        }

        if (ev.key === "Enter") {

            ev.preventDefault();
            ev.stopPropagation();

            this.addValue(this.state.inputValue);
        }

        if (ev.key === "Escape") {

            ev.preventDefault();
            ev.stopPropagation();

            this.clearSearch();
        }

        if (
            ev.key === "Backspace" &&
            !this.state.inputValue &&
            this.values.length
        ) {

            ev.preventDefault();

            this.removeValue(
                this.values[this.values.length - 1]
            );
        }
    }

    onBlur() {

        clearTimeout(this.searchTimer);

        this.requestId++;
        this.state.suggestions = [];
    }
}
