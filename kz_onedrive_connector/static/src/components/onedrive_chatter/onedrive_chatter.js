/** @odoo-module **/

import {
    Component,
    onWillStart,
    useRef,
    useState,
    xml,
} from "@odoo/owl";

import {registry} from "@web/core/registry";
import {useService} from "@web/core/utils/hooks";
import {Chatter} from "@mail/chatter/web_portal/chatter";
import {patch} from "@web/core/utils/patch";


export class OneDriveChatter extends Component {

    static template = xml`
        <div class="o_onedrive_chatter">

            <!-- Header -->
            <div class="d-flex justify-content-between align-items-center mb-2">

                <div class="d-flex align-items-center">
                    <i class="fa fa-cloud me-2"/>
                    <strong>OneDrive</strong>
                </div>

                <div class="d-flex gap-2">

                    <!-- File -->
                    <button
                        type="button"
                        class="btn btn-sm btn-light"
                        t-on-click="uploadFile"
                        t-att-disabled="state.uploading"
                    >
                        <i class="fa fa-plus me-1"/>
                        File
                    </button>

                    <!-- Folder -->
                    <button
                        type="button"
                        class="btn btn-sm btn-light"
                        t-on-click="createFolder"
                        t-att-disabled="state.uploading"
                    >
                        <i class="fa fa-folder me-1"/>
                        Folder
                    </button>

                </div>

            </div>


            <!-- Hidden file input -->
            <input
                type="file"
                t-ref="fileInput"
                class="d-none"
                multiple="multiple"
                t-on-change="onFilesSelected"
            />


            <!-- Hidden folder input -->
            <input
                type="file"
                t-ref="folderInput"
                class="d-none"
                webkitdirectory="true"
                directory="true"
                multiple="multiple"
                t-on-change="onFolderSelected"
            />


            <!-- Content -->
            <div class="o_onedrive_files">

                <div class="text-uppercase text-muted small fw-bold mb-2">
                    Folders &amp; Files
                </div>


                <!-- Loading -->
                <t t-if="state.loading">

                    <div class="text-muted small py-2">
                        <i class="fa fa-spinner fa-spin me-1"/>
                        Loading...
                    </div>

                </t>


                <!-- Uploading -->
                <t t-elif="state.uploading">

                    <div class="text-muted small py-2">
                        <i class="fa fa-spinner fa-spin me-1"/>
                        Uploading files...
                    </div>

                </t>


                <t t-else="">

                    <!-- Business Record Folder -->
                    <div class="d-flex align-items-center mb-1">

                        <i class="fa fa-folder text-warning me-2"/>

                        <strong>
                            <t t-esc="state.recordName"/>
                        </strong>

                        <!-- REMOVE BUSINESS RECORD FOLDER -->
                        <t t-if="state.recordFolderId">

                            <button
                                type="button"
                                class="btn btn-sm btn-link text-danger ms-auto"
                                t-on-click="removeRecordFolder"
                                title="Remove folder"
                            >
                                <i class="fa fa-trash"/>
                            </button>

                        </t>

                    </div>


                    <!-- Files and Subfolders -->
                    <div class="ms-4">

                        <t t-if="state.items.length === 0">

                            <div class="text-muted small py-1">
                                No OneDrive documents found.
                            </div>

                        </t>


                        <t
                            t-foreach="state.items"
                            t-as="item"
                            t-key="item.id"
                        >

                            <div
                                class="d-flex justify-content-between align-items-center py-1"
                            >

                                <!-- Item name -->
                                <div
                                    class="d-flex align-items-center"
                                    style="cursor: pointer;"
                                    t-on-click="() => this.openItem(item)"
                                >

                                    <i
                                        t-att-class="
                                            item.item_type === 'folder'
                                                ? 'fa fa-folder text-warning me-2'
                                                : 'fa fa-file-o me-2'
                                        "
                                    />

                                    <span>
                                        <t t-esc="item.name"/>
                                    </span>

                                </div>


                                <!-- Actions -->
                                <div class="d-flex align-items-center">

                                    <!-- Download -->
                                    <t t-if="item.item_type === 'file'">

                                        <button
                                            type="button"
                                            class="btn btn-sm btn-link"
                                            t-on-click="() => this.downloadItem(item)"
                                            title="Download"
                                        >
                                            <i class="fa fa-download"/>
                                        </button>

                                    </t>


                                    <!-- REMOVE FILE / SUBFOLDER -->
                                    <button
                                        type="button"
                                        class="btn btn-sm btn-link text-danger"
                                        t-on-click="() => this.removeItem(item)"
                                        title="Remove"
                                    >
                                        <i class="fa fa-trash"/>
                                    </button>

                                </div>

                            </div>

                        </t>

                    </div>

                </t>

            </div>

        </div>
    `;


    /*
     * IMPORTANT:
     * Register the component so that
     *
     * <OneDriveChatter .../>
     *
     * used inside mail.Chatter can resolve correctly.
     */
    static components = {
        OneDriveChatter,
    };


    setup() {

        this.orm = useService("orm");
        this.notification = useService("notification");

        this.fileInput = useRef("fileInput");
        this.folderInput = useRef("folderInput");


        this.state = useState({

            loading: true,

            uploading: false,

            recordName: "",

            recordFolderId: false,

            items: [],

            selectedFiles: [],

            resModel: "",

            resId: false,

        });


        /*
         * Chatter provides the current business record.
         *
         * Example:
         *
         * sale.order / 7
         * account.move / 8
         */
        this.resModel = this.props.resModel;
        this.resId = this.props.resId;


        onWillStart(async () => {

            await this.loadItems();

        });

    }


    // =========================================================
    // LOAD CURRENT BUSINESS RECORD + ONEDRIVE ITEMS
    // =========================================================

    async loadItems() {

        if (!this.resModel || !this.resId) {

            this.state.loading = false;

            return;

        }


        try {

            const result = await this.orm.call(
                "kz.onedrive.item",
                "get_chatter_items",
                [
                    this.resModel,
                    this.resId,
                ],
            );


            this.state.recordName =
                result.record_name || "";


            this.state.recordFolderId =
                result.record_folder_id || false;


            this.state.items =
                result.items || [];


            this.state.resModel =
                this.resModel;


            this.state.resId =
                this.resId;

        } catch (error) {

            console.error(
                "Failed to load OneDrive items:",
                error
            );

            this.notification.add(
                "Unable to load OneDrive files.",
                {
                    type: "danger",
                }
            );

        } finally {

            this.state.loading = false;

        }

    }


    // =========================================================
    // FILE PICKER
    // =========================================================

    uploadFile() {

        if (this.fileInput.el) {

            this.fileInput.el.click();

        }

    }


    // =========================================================
    // FOLDER PICKER
    // =========================================================

    createFolder() {

        if (this.folderInput.el) {

            this.folderInput.el.click();

        }

    }


    // =========================================================
    // FILE SELECTED
    // =========================================================

    async onFilesSelected(ev) {

        const files = Array.from(
            ev.target.files || []
        );


        if (!files.length) {

            return;

        }


        this.state.selectedFiles = files;

        this.state.uploading = true;


        try {

            const uploadFiles = [];


            for (const file of files) {

                const content =
                    await this.readFileAsBase64(file);


                uploadFiles.push({

                    name: file.name,

                    content: content,

                    mime_type:
                        file.type ||
                        "application/octet-stream",

                    relative_path:
                        file.name,

                });

            }


            await this.uploadFiles(uploadFiles);

        } catch (error) {

            console.error(
                "File upload failed:",
                error
            );

            this.notification.add(
                "File upload failed.",
                {
                    type: "danger",
                }
            );

        } finally {

            this.state.uploading = false;

            ev.target.value = "";

        }

    }


    // =========================================================
    // FOLDER SELECTED
    // =========================================================

    async onFolderSelected(ev) {

        const files = Array.from(
            ev.target.files || []
        );


        if (!files.length) {

            return;

        }


        this.state.selectedFiles = files;

        this.state.uploading = true;


        try {

            const uploadFiles = [];


            for (const file of files) {

                const content =
                    await this.readFileAsBase64(file);


                uploadFiles.push({

                    name: file.name,

                    content: content,

                    mime_type:
                        file.type ||
                        "application/octet-stream",

                    relative_path:
                        file.webkitRelativePath ||
                        file.name,

                });

            }


            await this.uploadFiles(uploadFiles);

        } catch (error) {

            console.error(
                "Folder upload failed:",
                error
            );

            this.notification.add(
                "Folder upload failed.",
                {
                    type: "danger",
                }
            );

        } finally {

            this.state.uploading = false;

            ev.target.value = "";

        }

    }


    // =========================================================
    // UPLOAD FILES TO ODOO
    // =========================================================

    async uploadFiles(files) {

        if (!this.resModel || !this.resId) {

            this.notification.add(
                "Unable to identify the current Odoo record.",
                {
                    type: "danger",
                }
            );

            return;

        }


        const result = await this.orm.call(
            "kz.onedrive.item",
            "upload_chatter_files",
            [
                this.resModel,
                this.resId,
                files,
            ],
        );


        if (result.success) {

            this.notification.add(
                result.message ||
                "Files uploaded successfully.",
                {
                    type: "success",
                }
            );


            this.state.loading = true;

            await this.loadItems();

        } else {

            throw new Error(
                result.message ||
                "Upload failed."
            );

        }

    }


    // =========================================================
    // READ FILE AS BASE64
    // =========================================================

    readFileAsBase64(file) {

        return new Promise((resolve, reject) => {

            const reader = new FileReader();


            reader.onload = () => {

                const result = reader.result;

                const base64 =
                    result.split(",")[1];

                resolve(base64);

            };


            reader.onerror = () => {

                reject(
                    new Error(
                        `Unable to read file: ${file.name}`
                    )
                );

            };


            reader.readAsDataURL(file);

        });

    }


    // =========================================================
    // OPEN ITEM
    // =========================================================

    openItem(item) {

        if (item.web_url) {

            window.open(
                item.web_url,
                "_blank"
            );

        }

    }


    // =========================================================
    // DOWNLOAD ITEM
    // =========================================================

    downloadItem(item) {

        if (
            item.attachment_id &&
            item.attachment_id[0]
        ) {

            window.open(
                `/web/content/${item.attachment_id[0]}?download=true`,
                "_blank"
            );

            return;

        }


        /*
         * Fallback:
         * If no Odoo attachment exists,
         * open the OneDrive file.
         */
        if (item.web_url) {

            window.open(
                item.web_url,
                "_blank"
            );

        }

    }


    // =========================================================
    // REMOVE FILE / SUBFOLDER
    // =========================================================

    async removeItem(item) {

        if (!item.id) {

            return;

        }


        const confirmed = window.confirm(
            `Are you sure you want to remove "${item.name}" from OneDrive?`
        );


        if (!confirmed) {

            return;

        }


        try {

            this.state.loading = true;


            const result = await this.orm.call(
                "kz.onedrive.item",
                "remove_chatter_item",
                [
                    item.id,
                ],
            );


            if (result.success) {

                this.notification.add(
                    result.message ||
                    "Item removed from OneDrive.",
                    {
                        type: "success",
                    }
                );


                await this.loadItems();

            } else {

                throw new Error(
                    result.message ||
                    "Unable to remove item."
                );

            }

        } catch (error) {

            console.error(
                "Failed to remove OneDrive item:",
                error
            );


            this.notification.add(
                "Unable to remove the item from OneDrive.",
                {
                    type: "danger"
                }
            );


            this.state.loading = false;

        }

    }


    // =========================================================
    // REMOVE BUSINESS RECORD FOLDER
    // =========================================================

    async removeRecordFolder() {

        if (!this.state.recordFolderId) {

            return;

        }


        const confirmed = window.confirm(
            `Are you sure you want to remove the folder "${this.state.recordName}" from OneDrive?`
        );


        if (!confirmed) {

            return;

        }


        try {

            this.state.loading = true;


            const result = await this.orm.call(
                "kz.onedrive.item",
                "remove_chatter_item",
                [
                    this.state.recordFolderId,
                ],
            );


            if (result.success) {

                this.notification.add(
                    result.message ||
                    "Folder removed from OneDrive.",
                    {
                        type: "success",
                    }
                );


                await this.loadItems();

            } else {

                throw new Error(
                    result.message ||
                    "Unable to remove folder."
                );

            }

        } catch (error) {

            console.error(
                "Failed to remove business record folder:",
                error
            );


            this.notification.add(
                "Unable to remove the folder from OneDrive.",
                {
                    type: "danger"
                }
            );


            this.state.loading = false;

        }

    }

}


/*
 * ============================================================
 * REGISTER COMPONENT INSIDE ODOO CHATTER
 * ============================================================
 *
 * This is required because the XML inserted into
 * mail.Chatter uses:
 *
 *     <OneDriveChatter .../>
 *
 * Therefore the component must be available through
 * Chatter.components.
 */
patch(Chatter, {

    components: {

        ...Chatter.components,

        OneDriveChatter,

    },

});


/*
 * Also register the component in the Odoo component registry.
 */
registry.category("components").add(
    "OneDriveChatter",
    OneDriveChatter
);
