from odoo import fields, models

class DomainCategory(models.Model):
    _name = "domain.category"
    _description = "Domain Category"
    _order = "name"

    name = fields.Char(string="Category Name",required=True,translate=True)
    description = fields.Text(string="Description")
    active = fields.Boolean(default=True)
