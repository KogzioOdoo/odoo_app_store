/** @odoo-module **/

import { Component, onWillStart, useState, xml } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

function parseCsv(text) {
    const rows = [];
    let row = [];
    let cell = "";
    let inQuotes = false;

    for (let i = 0; i < text.length; i++) {
        const char = text[i];
        const next = text[i + 1];

        if (char === '"') {
            if (inQuotes && next === '"') {
                cell += '"';
                i += 1;
            } else {
                inQuotes = !inQuotes;
            }
            continue;
        }

        if (char === "," && !inQuotes) {
            row.push(cell);
            cell = "";
            continue;
        }

        if ((char === "\n" || char === "\r") && !inQuotes) {
            if (char === "\r" && next === "\n") {
                i += 1;
            }

            row.push(cell);
            rows.push(row);
            row = [];
            cell = "";
            continue;
        }

        cell += char;
    }

    if (cell.length || row.length) {
        row.push(cell);
        rows.push(row);
    }

    return rows.filter((r) =>
        r.some((value) => String(value).trim() !== "")
    );
}

class OneDriveFilePreviewField extends Component {
    static template = xml`
        <div class="o_onedrive_file_preview"
             style="
                 width: 100%;
                 min-width: 0;
                 height: 70vh;
                 min-height: 600px;
                 display: flex;
                 justify-content: center;
                 align-items: center;
                 overflow: hidden;
             ">

            <!-- Loading -->
            <t t-if="state.loading">
                <div class="alert alert-secondary m-auto">
                    Loading preview…
                </div>
            </t>

            <!-- Error -->
            <t t-elif="state.error">
                <div class="alert alert-warning m-auto">
                    <t t-esc="state.error"/>
                </div>
            </t>

            <!-- Image -->
            <t t-elif="previewKind === 'image'">
                <div style="
                    width: 100%;
                    height: 100%;
                    display: flex;
                    justify-content: center;
                    align-items: center;
                ">
                    <img t-att-src="fileUrl"
                         style="
                             display: block;
                             max-width: 90%;
                             max-height: 90%;
                             width: auto;
                             height: auto;
                             object-fit: contain;
                         "/>
                </div>
            </t>

            <!-- PDF -->
            <t t-elif="previewKind === 'pdf'">
                <div style="
                    width: 100%;
                    height: 100%;
                    display: flex;
                    justify-content: center;
                    align-items: center;
                ">
                    <iframe t-att-src="fileUrl"
                            style="
                                display: block;
                                width: 95%;
                                height: 100%;
                                border: none;
                            "/>
                </div>
            </t>

            <!-- Audio -->
            <t t-elif="previewKind === 'audio'">
                <div style="
                    width: 100%;
                    height: 100%;
                    display: flex;
                    flex-direction: column;
                    justify-content: center;
                    align-items: center;
                    text-align: center;
                    padding: 30px;
                ">
                    <div class="fw-bold mb-4"
                         style="font-size: 20px;"
                         t-esc="fileName"/>

                    <audio t-att-src="fileUrl"
                           controls="controls"
                           preload="metadata"
                           style="
                               width: 80%;
                               max-width: 900px;
                           "/>
                </div>
            </t>

            <!-- Video -->
            <t t-elif="previewKind === 'video'">
                <div style="
                    width: 100%;
                    height: 100%;
                    display: flex;
                    justify-content: center;
                    align-items: center;
                ">
                    <video t-att-src="fileUrl"
                           controls="controls"
                           preload="metadata"
                           style="
                               display: block;
                               width: 90%;
                               max-width: 1200px;
                               max-height: 90%;
                               height: auto;
                               object-fit: contain;
                           "/>
                </div>
            </t>

            <!-- CSV -->
            <t t-elif="previewKind === 'csv'">
                <div style="
                    width: 95%;
                    max-width: 1400px;
                    max-height: 90%;
                    overflow: auto;
                    margin: auto;
                ">
                    <table class="table table-sm table-striped table-bordered mb-0">
                        <thead t-if="state.csvRows.length">
                            <tr>
                                <th t-foreach="state.csvRows[0]"
                                    t-as="header"
                                    t-key="header_index"
                                    t-esc="header"/>
                            </tr>
                        </thead>

                        <tbody>
                            <tr t-foreach="state.csvRows.slice(1)"
                                t-as="row"
                                t-key="row_index">

                                <td t-foreach="row"
                                    t-as="cell"
                                    t-key="cell_index"
                                    t-esc="cell"/>
                            </tr>
                        </tbody>
                    </table>
                </div>
            </t>

            <!-- Plain Text -->
            <t t-elif="previewKind === 'text'">
                <div style="
                    width: 100%;
                    height: 100%;
                    display: flex;
                    justify-content: center;
                    align-items: center;
                ">
                    <pre style="
                        width: 90%;
                        max-width: 1200px;
                        max-height: 90%;
                        overflow: auto;
                        margin: auto;
                        padding: 25px;
                        white-space: pre-wrap;
                        text-align: left;
                        font-size: 16px;
                        line-height: 1.6;
                    "
                    t-esc="state.textContent"/>
                </div>
            </t>

            <!-- Office Documents -->
            <t t-elif="previewKind === 'office' and officePreviewUrl">
                <div style="
                    width: 100%;
                    height: 100%;
                    display: flex;
                    justify-content: center;
                    align-items: center;
                ">
                    <iframe t-att-src="officePreviewUrl"
                            style="
                                display: block;
                                width: 95%;
                                height: 100%;
                                border: none;
                            "/>
                </div>
            </t>

            <!-- Office Preview Not Available -->
            <t t-elif="previewKind === 'office'">
                <div class="alert alert-info m-auto text-center">
                    Inline preview is not available for this Office file
                    (Graph preview may require OneDrive for Business).
                    Please use Download or Open in OneDrive.
                </div>
            </t>

            <!-- Unsupported -->
            <t t-else="">
                <div class="alert alert-info m-auto text-center">
                    Preview is not supported for this file type.
                    Please use the Download button.
                </div>
            </t>

        </div>
    `;

    static props = {
        ...standardFieldProps,
    };

    static supportedTypes = ["char"];

    setup() {
        this.state = useState({
            loading: false,
            error: null,
            textContent: "",
            csvRows: [],
        });

        onWillStart(async () => {
            if (!["csv", "text"].includes(this.previewKind)) {
                return;
            }

            this.state.loading = true;

            try {
                const response = await fetch(this.fileUrl, {
                    credentials: "same-origin",
                });

                if (!response.ok) {
                    throw new Error(
                        `Unable to load file (${response.status})`
                    );
                }

                const text = await response.text();

                if (this.previewKind === "csv") {
                    this.state.csvRows = parseCsv(text);

                    if (!this.state.csvRows.length) {
                        this.state.error = "CSV file is empty.";
                    }
                } else {
                    this.state.textContent = text;
                }
            } catch (error) {
                this.state.error =
                    error.message || "Unable to preview this file.";
            } finally {
                this.state.loading = false;
            }
        });
    }

    get fileUrl() {
        return this.props.record.data[this.props.name] || "";
    }

    get mimeType() {
        return this.props.record.data.mime_type || "";
    }

    get fileName() {
        return this.props.record.data.file_name || "";
    }

    get officePreviewUrl() {
        return this.props.record.data.office_preview_url || "";
    }

    get previewKind() {
        const kind = this.props.record.data.preview_kind;

        if (kind) {
            return kind;
        }

        // Fallback if wizard fields were not upgraded yet
        const mime = (this.mimeType || "").toLowerCase();
        const name = (
            this.fileName ||
            this.fileUrl ||
            ""
        ).toLowerCase();

        if (
            mime.startsWith("image/") ||
            /\.(png|jpe?g|gif|webp|bmp|svg)$/.test(name)
        ) {
            return "image";
        }

        if (
            mime === "application/pdf" ||
            name.endsWith(".pdf")
        ) {
            return "pdf";
        }

        if (
            mime.startsWith("audio/") ||
            /\.(mp3|wav|ogg|m4a|aac|flac)$/.test(name)
        ) {
            return "audio";
        }

        if (
            mime.startsWith("video/") ||
            /\.(mp4|webm|mov|mkv)$/.test(name)
        ) {
            return "video";
        }

        if (
            [
                "text/csv",
                "application/csv",
                "text/comma-separated-values",
            ].includes(mime)
            || name.endsWith(".csv")
        ) {
            return "csv";
        }

        if (mime.startsWith("text/")) {
            return "text";
        }

        if (
            mime.includes("msword") ||
            mime.includes("officedocument") ||
            mime.includes("ms-excel") ||
            mime.includes("ms-powerpoint") ||
            /\.(docx?|xlsx?|pptx?|rtf)$/.test(name)
        ) {
            return "office";
        }

        return "unsupported";
    }
}

registry.category("fields").add("onedrive_file_preview", {
    component: OneDriveFilePreviewField,
    supportedTypes: ["char"],
});