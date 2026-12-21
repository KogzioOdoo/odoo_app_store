/** @odoo-module **/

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
                i++;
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
                i++;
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

function getPreviewType(mimeType, fileName) {
    const mime = (mimeType || "").toLowerCase();
    const name = (fileName || "").toLowerCase();

    if (
        mime.startsWith("image/") ||
        /\.(png|jpe?g|gif|webp|bmp|svg)$/.test(name)
    ) {
        return "image";
    }

    if (mime === "application/pdf" || name.endsWith(".pdf")) {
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
        ["text/csv", "application/csv",
            "text/comma-separated-values"].includes(mime) ||
        name.endsWith(".csv")
    ) {
        return "csv";
    }

    if (
        mime.startsWith("text/") ||
        /\.(txt|log|json|xml|md)$/.test(name)
    ) {
        return "text";
    }

    if (
        mime.includes("officedocument") ||
        mime.includes("msword") ||
        mime.includes("ms-excel") ||
        mime.includes("ms-powerpoint") ||
        /\.(docx?|xlsx?|pptx?|rtf)$/.test(name)
    ) {
        return "office";
    }

    return "unsupported";
}

function showMessage(container, message, type = "info") {
    const alert = document.createElement("div");
    alert.className = `alert alert-${type} m-4 text-center`;
    alert.textContent = message;
    container.replaceChildren(alert);
}

function renderCsv(container, rows) {
    if (!rows.length) {
        showMessage(container, "CSV file is empty.");
        return;
    }

    const wrapper = document.createElement("div");
    wrapper.className = "table-responsive w-100 p-3";
    wrapper.style.maxHeight = "75vh";
    wrapper.style.overflow = "auto";

    const table = document.createElement("table");
    table.className = "table table-sm table-striped table-bordered";

    const thead = document.createElement("thead");
    const headerRow = document.createElement("tr");

    rows[0].forEach((value) => {
        const th = document.createElement("th");
        th.textContent = value;
        headerRow.appendChild(th);
    });

    thead.appendChild(headerRow);
    table.appendChild(thead);

    const tbody = document.createElement("tbody");

    rows.slice(1).forEach((row) => {
        const tr = document.createElement("tr");

        row.forEach((value) => {
            const td = document.createElement("td");
            td.textContent = value;
            tr.appendChild(td);
        });

        tbody.appendChild(tr);
    });

    table.appendChild(tbody);
    wrapper.appendChild(table);
    container.replaceChildren(wrapper);
}

function renderMedia(container, type, url, fileName) {
    const wrapper = document.createElement("div");

    wrapper.style.width = "100%";
    wrapper.style.height = "100%";
    wrapper.style.minHeight = "600px";
    wrapper.style.display = "flex";
    wrapper.style.justifyContent = "center";
    wrapper.style.alignItems = "center";
    wrapper.style.padding = "15px";

    let element;

    if (type === "pdf") {
        element = document.createElement("iframe");
        element.style.width = "100%";
        element.style.height = "75vh";
        element.style.border = "none";
    } else if (type === "image") {
        element = document.createElement("img");
        element.style.maxWidth = "95%";
        element.style.maxHeight = "75vh";
        element.style.objectFit = "contain";
        element.alt = fileName;
    } else if (type === "audio") {
        element = document.createElement("audio");
        element.controls = true;
        element.preload = "metadata";
        element.style.width = "80%";
    } else if (type === "video") {
        element = document.createElement("video");
        element.controls = true;
        element.preload = "metadata";
        element.style.maxWidth = "95%";
        element.style.maxHeight = "75vh";
    }

    element.src = url;
    wrapper.appendChild(element);
    container.replaceChildren(wrapper);
}

async function initializePortalPreview(container) {
    if (container.dataset.initialized === "true") {
        return;
    }

    container.dataset.initialized = "true";

    const url = container.dataset.url;
    const fileName = container.dataset.filename || "document";
    const mimeType = container.dataset.mimetype || "";

    if (!url) {
        showMessage(container, "Document preview URL is missing.", "warning");
        return;
    }

    const previewType = getPreviewType(mimeType, fileName);
    console.log("Detected preview type:", previewType);
    console.log("Preview URL:", url);
    console.log("MIME type:", mimeType);
    console.log("File name:", fileName);

    if (previewType === "office") {
        const officePreviewUrl = container.dataset.officePreviewUrl;

        if (officePreviewUrl) {
            const iframe = document.createElement("iframe");

            iframe.src = officePreviewUrl;
            iframe.style.width = "95%";
            iframe.style.height = "100%";
            iframe.style.minHeight = "600px";
            iframe.style.border = "none";
            iframe.setAttribute("allowfullscreen", "true");

            container.replaceChildren(iframe);
        } else {
            showMessage(
                container,
                "Inline preview is not available for this Office file. Please use the Download button.",
                "info"
            );
        }

        return;
    }

    if (previewType === "unsupported") {
        showMessage(
            container,
            "Preview is not supported for this file type. Please use the Download button.",
            "info"
        );
        return;
    }

    if (["pdf", "image", "audio", "video"].includes(previewType)) {
        renderMedia(container, previewType, url, fileName);
        return;
    }

    if (previewType === "csv" || previewType === "text") {
        showMessage(container, "Loading preview...", "secondary");

        try {
            const response = await fetch(url, {
                credentials: "same-origin",
            });

            if (!response.ok) {
                throw new Error(`Unable to load document (${response.status}).`);
            }

            const text = await response.text();

            if (previewType === "csv") {
                renderCsv(container, parseCsv(text));
            } else {
                const pre = document.createElement("pre");
                pre.textContent = text;
                pre.style.width = "95%";
                pre.style.maxHeight = "75vh";
                pre.style.overflow = "auto";
                pre.style.whiteSpace = "pre-wrap";
                pre.style.padding = "20px";
                pre.style.textAlign = "left";

                container.replaceChildren(pre);
            }
        } catch (error) {
            showMessage(
                container,
                error.message || "Unable to preview this document.",
                "warning"
            );
        }
    }
}

function initializeAllPortalPreviews() {
    console.log("OneDrive Portal Preview JS loaded");

    const containers = document.querySelectorAll(
        ".o_onedrive_portal_preview"
    );

    console.log("Preview containers found:", containers.length);

    containers.forEach((container) => {
        console.log("Initializing preview:", container.dataset);
        initializePortalPreview(container);
    });
}

if (document.readyState === "loading") {
    document.addEventListener(
        "DOMContentLoaded",
        initializeAllPortalPreviews
    );
} else {
    initializeAllPortalPreviews();
}
