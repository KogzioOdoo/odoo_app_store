# OneDrive Connector
Connect Odoo with Microsoft OneDrive for seamless document synchronization,

approval-based scheduled sync, management, sharing, preview, chatter

integration, and portal access.
## Features
### Microsoft OneDrive Authentication
·	Connect Odoo with Microsoft OneDrive using secure OAuth authentication.
·	Authenticate through Microsoft and use the connected OneDrive account

from Odoo.
·	Manage authenticated Microsoft Graph API operations from the connector.
### Bi-Directional Deletion with Deletion Wizard
·	Deletions are handled in both directions so Odoo and OneDrive stay

consistent.
·	Odoo to OneDrive: archiving a synchronized document in Odoo Documents

also deletes the linked OneDrive item, and the Odoo document is unlinked

from the removed item with its sync status reset.
·	Removing an item from the OneDrive panel in a record's chatter deletes it

from OneDrive.
·	OneDrive to Odoo: items deleted in OneDrive are detected when the

OneDrive items are refreshed.
·	Authorized users see the OneDrive Item Deleted wizard with the OneDrive

path of the deleted item.
·	Delete from Odoo removes the linked Odoo document and attachment.
·	Keep in Odoo keeps the Odoo document and removes the item from the

OneDrive sync view.
·	Several pending deletions are handled one after another in a single

sequence.
### Manage OneDrive from Odoo
·	The OneDrive app reflects the user's OneDrive inside Odoo in kanban and

list views.
·	Manage OneDrive without opening it: open folders, preview, download,

share, or use Open in OneDrive when needed.
·	Create in OneDrive creates a folder or uploads a file directly in

OneDrive from Odoo, under the selected parent folder.
·	Refresh fetches the current state of OneDrive into Odoo according to

the user's permissions.
·	Refresh also detects items deleted in OneDrive and opens the deletion

wizard.
### Scheduled Sync with Approval Workflow
·	Enable scheduled processing of OneDrive files and directories (OneDrive

to Odoo) from the Odoo Settings.
·	Background jobs run every five minutes and detect new folders and files

in OneDrive.
·	Each detected item creates an approval request, and nothing is created

in Odoo Documents until a responsible user approves it.
·	Approve or reject requests from the Scheduled Approvals menu.
·	Requests move through Pending Approval, Processing, Approved, Rejected,

Completed, and Failed states.
·	Failed requests keep the error details for troubleshooting.
·	Only system administrators can change the scheduling settings.
### Create Directories from Scheduled Approvals
·	Scheduled detection creates approval requests for new OneDrive folders as

well as files.
·	Approving a OneDrive folder request creates the directory in Odoo

Documents.
·	Parent directories are processed before their sub-directories.
### Approval Reminders
·	Pending approvals create To-Do activities for the responsible users.
·	Personal items are routed to their owner, and company items are routed to

the OneDrive responsible user.
·	Approval requests keep chatter history and activity tracking.
### Bi-Directional Document Sync
·	Synchronize files and folders between Odoo and Microsoft OneDrive.
·	Reflect supported OneDrive files and folders in Odoo Documents.
·	Synchronize Odoo documents to their mapped OneDrive locations.
·	Retain the corresponding OneDrive item reference for synchronized

documents.
·	Support document updates between Odoo and OneDrive.
### Real-Time Synchronization Status
·	Track Pending, Syncing, Synced, and Failed states for each item.
·	Store the last synchronization time.
·	Store synchronization errors for troubleshooting.
·	Keep the related OneDrive item information with the Odoo document.
### Directory Creation & OneDrive Mapping
·	Create directories and sub-directories from Odoo.
·	Map Odoo document directories to corresponding OneDrive folders.
·	Create required OneDrive folders for mapped document locations.
·	Maintain directory relationships for document synchronization.
### Create OneDrive Documents from Odoo
·	Create new Odoo documents in a mapped OneDrive location.
·	Detect new Odoo documents that require synchronization.
·	Read the Odoo attachment content.
·	Upload the document to the corresponding OneDrive folder.
·	Store the OneDrive item ID for future synchronization.
·	Handle existing or already synchronized documents appropriately.
### OneDrive in Record Chatter
·	A OneDrive panel is added to the chatter of Odoo records.
·	Upload files, create folders, download items, and remove items without

leaving the record.
·	Each record gets its own OneDrive folder named after the record.
### Automatic Record Attachment Upload
·	Attachments added to Odoo records are uploaded to the OneDrive folder of

the record.
·	The OneDrive item is linked back to the attachment and the related

record.
### Company & Personal Document Scope
·	Classify folders and documents as Company or Personal.
·	Personal items always have an owner, and Company items cannot have a

personal owner.
·	The OneDrive Responsible group classifies root folders without granting

access to other users' personal documents.
### Upload, Preview & Download Documents
·	Upload files into document directories.
·	Preview images, PDF, audio, video, CSV, and text files directly from

Odoo.
·	Preview Word, Excel, and PowerPoint files through the Microsoft Office

preview.
·	Download documents from the Odoo interface.
### Document Tags & Directory Tags Management
·	Add tags to documents.
·	Add tags to directories.
·	Edit and manage existing tags.
·	Use tags to classify and locate documents more efficiently.
### Advanced Search, Filters & Grouping
·	Search documents using the document search interface.
·	Filter by directory, no directory, document tags, directory tags,

personal documents, and synchronization status.
·	Group documents by directory, created date, created by, or document

tags.
·	Combine search, filters, and grouping for faster document navigation.
### Quick Access to Tags & Directories
·	Access document tags from the Documents configuration menu.
·	Access directory tags from the Documents configuration menu.
·	Open document directories from the Documents menu.
·	Navigate between document locations without unnecessary steps.
### Share Documents & Directories Easily
·	Share documents with selected users.
·	Share directories with selected users.
·	Send document sharing notifications by email.
·	Use the document sharing wizard for controlled sharing workflows.
### View Related Files
·	View documents available in sub-directories or linked directories.
·	Navigate between related document locations.
·	Access related files without repeatedly returning to the main directory.
### Bulk Actions & Multi-Select Management
·	Select multiple documents at once.
·	Change the directory of multiple selected documents.
·	Change tags for multiple selected documents.
·	Share multiple documents in one action.
·	Download multiple documents as a ZIP file.
### Customizable Email Templates
·	Use an editable email template for document sharing notifications.
·	Customize notification content according to the workflow.
### Portal Document Access & Preview
·	Provide portal users with access to Company documents and their own

Personal documents.
·	Browse accessible Company and Personal folders from the Odoo portal.
·	Allow portal users to preview and download supported documents.
·	Give portal users document access without requiring a backend login.
·	Portal access follows the Company or Personal scope of each folder.
## Why Use OneDrive Connector?
Managing documents across Odoo and Microsoft OneDrive can otherwise require

repeated manual uploads, downloads, and folder navigation.
OneDrive Connector brings both systems together so users can work with

documents from Odoo while keeping the connected OneDrive storage

synchronized, with approvals that keep scheduled synchronization under

control.
The connector provides document synchronization, approval workflows,

directory mapping, document management, preview and download, sharing, tags,

search, filters, grouping, bulk actions, chatter integration, portal access,

and controlled deletion workflows.
## How It Works
### OneDrive Authentication
Odoo OneDrive Configuration
        ↓
Microsoft OAuth Authentication
        ↓
Access / Refresh Tokens
        ↓
Microsoft Graph API
        ↓
Connected OneDrive

### Scheduled Sync with Approval
Scheduled Job (every 5 minutes)
        ↓
Detect New OneDrive Folders / Files
        ↓
Create Approval Request + To-Do Activity
        ↓
Responsible User Approves or Rejects
        ↓
Approved: Create Item in Odoo Documents
Rejected: No item is created

### Bi-Directional Document Synchronization
Microsoft OneDrive
        ↓
OneDrive Files / Folders
        ↓
Microsoft Graph API
        ↓
Odoo OneDrive Items
        ↓
Odoo Documents

Odoo Documents
        ↓
Mapped OneDrive Directory
        ↓
Read Document Attachment
        ↓
Upload / Update OneDrive File
        ↓
Store OneDrive Item ID

### Bi-Directional Deletion
#### Odoo to OneDrive
Archive Synchronized Document in Odoo
        ↓
Linked OneDrive Item Deleted

#### OneDrive to Odoo
Refresh OneDrive Items
        ↓
Deleted OneDrive Item Detected
        ↓
Deletion Wizard (OneDrive Item Deleted)
        ↓
Delete from Odoo  /  Keep in Odoo

###     OneDrive in Record Chatter
Odoo Record
        ↓
OneDrive Chatter Panel
        ↓
Upload File / Create Folder
        ↓
Record Folder in OneDrive
        ↓
Linked OneDrive Item in Odoo

### Portal Document Access
Odoo Documents
        ↓
Company / Own Personal Document
        ↓
Odoo Portal
        ↓
Portal User
        ↓
Preview / Download Document

## Technical Highlights
·	Built for Odoo 19.
·	Uses Microsoft Graph API for OneDrive operations.
·	Uses OAuth authentication for secure Microsoft account connection.
·	Supports access-token and refresh-token handling.
·	Supports OneDrive file and folder synchronization.
·	Creates approval requests for scheduled OneDrive to Odoo

synchronization.
·	Maintains OneDrive item references on synchronized Odoo documents.
·	Supports Odoo Documents directory mapping to OneDrive folders.
·	Supports document creation from Odoo and synchronization to OneDrive.
·	Supports document updates between Odoo and OneDrive.
·	Provides bi-directional deletion with a Deletion Wizard for items

deleted in OneDrive.
·	Provides synchronization status and synchronization error information.
·	Provides document preview and download functionality.
·	Provides a OneDrive chatter component for Odoo records.
·	Provides document and directory tagging.
·	Provides search, filtering, and grouping functionality.
·	Provides bulk document actions including directory and tag changes.
·	Provides document and directory sharing workflows.
·	Provides Company and Personal document scope with a OneDrive Responsible

security group.
·	Provides portal document access and preview.
·	Integrates with Odoo Documents and chatter functionality.
## Installation
1.	Copy the kz_onedrive_connector module into your Odoo custom addons

directory.
2.	Make sure the custom addons path is included in your Odoo configuration.
3.	Restart the Odoo server.
4.	Update the Apps list if required.
5.	Install OneDrive Connector from the Odoo Apps menu.
6.	Configure the Microsoft OneDrive connection from the OneDrive

configuration menu.
7.	Complete the Microsoft OAuth authentication process.
## Usage
### Connect Microsoft OneDrive
1.	Open the OneDrive configuration from the Odoo menu.
2.	Create or open an OneDrive configuration.
3.	Configure the required Microsoft application details.
4.	Use the connection action to start Microsoft OAuth authentication.
5.	Authorize the application with Microsoft.
6.	Complete the authentication flow and connect the OneDrive account.
### Manage OneDrive from Odoo
1.	Open the OneDrive Items menu.
2.	Click Refresh to load the current state of OneDrive.
3.	Create a new item, choose a parent folder, and click Create in OneDrive.
4.	The folder or file is created directly in OneDrive.
### Synchronize OneDrive Documents
1.	Open the OneDrive items from the Odoo interface.
2.	Refresh the items to fetch files and folders from Microsoft OneDrive.
3.	OneDrive items are reflected in the Odoo OneDrive interface.
4.	Mapped documents and directories are synchronized with Odoo Documents.
### Enable Scheduled Sync with Approval
1.	Open the Odoo Settings as a system administrator.
2.	Enable OneDrive to Odoo.
3.	The scheduled jobs create approval requests for new items.
4.	Open the Scheduled Approvals menu.
5.	Approve a request to create the item in Odoo Documents, or reject it.
### Create Documents from Odoo
1.	Open Odoo Documents.
2.	Create a new document in a mapped directory.
3.	Add the document attachment.
4.	The connector detects the new document.
5.	The document is uploaded to the corresponding OneDrive folder.
6.	The OneDrive item reference is stored with the Odoo document.
### Update Documents
1.	Open an existing synchronized Odoo document.
2.	Update the document content or attachment.
3.	The connector detects the document update.
4.	The corresponding OneDrive file is updated.
5.	The OneDrive item reference remains associated with the document.
### Bi-Directional Deletion: Item Deleted in OneDrive
1.	Refresh the OneDrive items.
2.	The OneDrive Item Deleted wizard appears for each deleted item.
3.	Choose Delete from Odoo to remove the linked Odoo document.
4.	Choose Keep in Odoo to keep the document and remove the sync item.
### Bi-Directional Deletion: Archive in Odoo
1.	Open an Odoo document linked to a OneDrive item.
2.	Archive the document.
3.	The linked OneDrive item is deleted and the document is unlinked.
### Use OneDrive from Record Chatter
1.	Open an Odoo record that has a chatter.
2.	Use the OneDrive panel to upload files or create folders.
3.	Download or remove items from the same panel.
4.	Files are stored in the OneDrive folder of the record.
### Upload, Preview & Download
1.	Open a document or OneDrive item.
2.	Use the available upload, preview, or download action.
3.	Supported files can be previewed directly from Odoo.
4.	Documents can be downloaded when required.
### Search, Filter & Group Documents
1.	Open the document list.
2.	Use the search bar to locate documents.
3.	Apply available filters.
4.	Group documents by directory, created date, created by, or tags.
5.	Combine search, filters, and grouping to locate documents efficiently.
### Bulk Document Actions
1.	Open the document list.
2.	Select multiple documents.
3.	Open the bulk actions menu.
4.	Choose Share, Download ZIP, Change Directory, or Change Tags.
### Share Documents & Directories
1.	Select a document or directory.
2.	Open the sharing action.
3.	Select the users who should receive access.
4.	Send the sharing notification by email.
### Portal Access
1.	Open the Odoo portal as a portal user.
2.	Company folders and your own Personal folders are listed.
3.	The portal user can open the document.
4.	Supported documents can be previewed or downloaded.
## Compatibility
The OneDrive Connector is designed for:
·	Odoo 19.0
·	Community Edition & Enterprise Edition
The module integrates with Microsoft OneDrive through the Microsoft Graph

API and uses Odoo Documents, Portal, Mail, and Web functionality.
Depends on:
·	base
·	web
·	mail
·	documents
·	portal
A Microsoft Entra application configured for OAuth authentication is required

for connecting Odoo with Microsoft OneDrive.
## Module Structure
kz_onedrive_connector/
├── controllers/
├── data/
├── models/
├── security/
├── services/
├── static/
│   ├── description/
│   └── src/
│       ├── components/
│       └── js/
├── views/
├── wizard/
└── __manifest__.py

## Support
Kogzio Solutions
Website: https://www.kogzio.com/
Email: info@kogzio.com
Professional Odoo Apps
## Note
If you face any issue while refreshing OneDrive items, add the following two

lines to your odoo.conf file and restart the Odoo server:
limit_time_cpu = 600
limit_time_real = 1200

