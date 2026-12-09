# Domain Builder

Domain Builder is an Odoo 19 application designed to create,
validate, manage and reuse domain configurations through an
intuitive visual interface.

The module simplifies business-record filtering with advanced
conditions, dynamic values, reusable templates and controlled
sharing while respecting native Odoo access permissions.

Compatible with Odoo 19 Community and Enterprise editions.

## Features

### Visual Domain Builder

- Create and edit domain conditions using a visual interface.
- Select target models, fields, operators and values.
- Combine conditions using AND, OR and nested logical groups.
- Support relational fields and related field paths.
- Access the domain expression editor in developer mode.

### Smart Value Selection

- Search and select accessible related records.
- Select multiple values using tags.
- Automatically map selected relational records to their IDs.
- Support In and Not In operators.
- Provide text suggestions for supported fields.
- Allow manual text entry and multiple text values.

### Dynamic Date Filters

- Today, Yesterday and Tomorrow.
- Relative week, month, quarter and year periods.
- Configurable Last and Next N periods.
- Custom date ranges.
- Context-aware and timezone-aware date evaluation.

### Dynamic User and Company Filters

- Current User.
- Active Company.
- Enabled Companies.
- Direct Subordinates.
- My Hierarchy.

Employee hierarchy filters require the Employees application,
linked employee records and appropriate access permissions.

### Domain Preview and Validation

- Display matching record counts.
- Preview accessible matching records.
- Perform server-side domain validation.
- Display validation errors and result warnings.
- Include archived records when required in matching results.
- Provide readable domain explanations and condition counts.

### Saved Domains and Categories

- Save domain configurations for future use.
- Organize configurations by business category.
- Search and group saved configurations.
- Archive configurations without deleting them.

### Ready-Made and Custom Templates

- Load standard templates for supported installed applications.
- Create custom reusable domain templates.
- Prevent duplicate standard templates within the same company.
- Create independent configurations using existing templates.

Available standard templates include:

- Active Customers
- Active Products
- Confirmed Sales Orders
- My Activities
- My Sales Orders
- Open Quotations
- Pending Transfers
- Unpaid Customer Invoices

Template availability depends on the installed Odoo applications.

### Private and Shared Domains

Control configuration visibility using:

- Private
- Selected Users
- Selected Groups
- Company

Sharing a configuration does not grant additional access
to the underlying business records.

### Dependent Domains

- Configure a source model and source record.
- Select compatible Many2one source and target fields.
- Evaluate dependent conditions using source-record values.
- Refresh the evaluated domain when required.
- Preview dependent matching records.

Dependent conditions are re-evaluated on refresh or preview,
rather than continuously in the background.

### JSON Import and Export

- Prepare supported domain conditions in JSON format.
- Apply compatible JSON conditions to domain configurations.
- Transfer supported conditions between compatible databases.
- Support selected scalar fields, direct Many2one references
  and supported dynamic expressions.
- Resolve transferred relational references using External IDs.

JSON transfer is available to authorized administrators.
Matching External IDs are required in the destination database.

### Revision History

- Track changes to saved domain conditions.
- Identify when and by whom changes were made.
- Compare previous and updated domain expressions.
- Restore earlier domain conditions when the target model
  is compatible.

### Security and Multi-Company Support

- Role-based configuration access.
- Configuration ownership and controlled sharing.
- Company-scoped domain configurations.
- Native Odoo access rights and record rule compatibility.
- Multi-company access restrictions.
- Domain evaluation within the applicable user context.

## User Roles

### Domain Builder User

- Create and manage personal domain configurations.
- Access permitted shared configurations.
- Use accessible domain templates.
- Preview and validate accessible business records.

### Domain Builder Administrator

- Manage permitted domain configurations.
- Manage domain categories.
- Load standard templates.
- Manage configuration sharing.
- Perform supported JSON import and export operations.

Native Odoo model permissions, record rules and company
restrictions continue to apply.

## Dependencies

Required modules:

- `base`
- `web`

Optional applications:

- Contacts
- Sales
- Inventory
- Accounting
- Employees

Optional applications are required only for their corresponding
business models, templates or employee hierarchy functionality.

## Installation

1. Copy the `kz_advanced_domain_builder` directory into the
   configured Odoo addons path.
2. Restart the Odoo server.
3. Activate developer mode.
4. Update the Apps List.
5. Search for Domain Builder.
6. Install the module.

## Configuration

1. Navigate to Settings > Users & Companies > Users.
2. Open the required user.
3. Select the Access Rights tab.
4. Assign the appropriate Domain Builder role.
5. Save the changes.

## Usage

1. Open the Domain Builder application.
2. Navigate to Domains and create a configuration.
3. Enter a configuration name.
4. Select the target model and an appropriate category.
5. Add domain conditions using fields, operators and values.
6. Review the matching record count and domain explanation.
7. Save the configuration and select Validate Domain.
8. Open Matching Records to inspect accessible results.
9. Configure sharing or save the configuration as a template
   when required.

## Configuration Tabs

- Summary: Condition count, domain explanation and description.
- Sharing: Ownership, company and configuration visibility.
- Dependencies: Related-record domain evaluation.
- Import / Export: Supported JSON domain transfer.
- Revision History: Domain change tracking, comparison and restoration.

## Compatibility

- Odoo Version: 19.0
- Editions: Community and Enterprise
- Technical Name: kz_advanced_domain_builder

Domain Builder operates independently of third-party
access management modules.

## Support

For technical assistance, bug reports or customization
requirements, contact Kogzio Solutions.

Email: info@kogzio.com

Website: https://www.kogzio.com

## Author

Kogzio Solutions
