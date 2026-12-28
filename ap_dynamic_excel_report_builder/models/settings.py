from odoo import fields, models
from odoo.exceptions import ValidationError

PREFIX = 'ap_dynamic_excel_report_builder.'
DEFAULTS = dict(manual_limit=20000, scheduled_limit=50000, depth=4, sheets=15,
                preview=20, preview_limit=100, batch=500, rows=100000, large=10000,
                attachment_mb=15, retention=7, history_days=90, cron_batch=5,
                retries=2, retry_minutes=30, precision=2, scheduling=True,
                cleanup=True, retain=False, external=False, retry=True,
                date_format='yyyy-mm-dd', datetime_format='yyyy-mm-dd hh:mm',
                style=0, template=0)


def options(env):
    params = env['ir.config_parameter'].sudo()
    result = {}
    for key, default in DEFAULTS.items():
        getter = {bool: params.get_bool, int: params.get_int, str: params.get_str}[type(default)]
        value = getter(PREFIX + key, default)
        if type(default) is int:
            value = max(0, int(value))
        result[key] = value
    for key in ('batch', 'rows', 'depth', 'manual_limit', 'scheduled_limit', 'cron_batch', 'preview_limit'):
        if not result[key]:
            raise ValidationError(env._("Report limits must be positive."))
    return result


class Settings(models.TransientModel):
    _inherit = 'res.config.settings'

    der_manual_limit = fields.Integer(string='Manual limit', default=20000, config_parameter=PREFIX + 'manual_limit')
    der_scheduled_limit = fields.Integer(string='Scheduled limit', default=50000, config_parameter=PREFIX + 'scheduled_limit')
    der_depth = fields.Integer(string='Depth', default=4, config_parameter=PREFIX + 'depth')
    der_sheets = fields.Integer(string='Sheets', default=15, config_parameter=PREFIX + 'sheets')
    der_preview = fields.Integer(string='Preview', default=20, config_parameter=PREFIX + 'preview')
    der_preview_limit = fields.Integer(string='Preview limit', default=100, config_parameter=PREFIX + 'preview_limit')
    der_batch = fields.Integer(string='Batch', default=500, config_parameter=PREFIX + 'batch')
    der_rows = fields.Integer(string='Rows', default=100000, config_parameter=PREFIX + 'rows')
    der_large = fields.Integer(string='Large', default=10000, config_parameter=PREFIX + 'large')
    der_attachment_mb = fields.Integer(string='Attachment mb', default=15, config_parameter=PREFIX + 'attachment_mb')
    der_retention = fields.Integer(string='Retention', default=7, config_parameter=PREFIX + 'retention')
    der_history_days = fields.Integer(string='History days', default=90, config_parameter=PREFIX + 'history_days')
    der_cron_batch = fields.Integer(string='Cron batch', default=5, config_parameter=PREFIX + 'cron_batch')
    der_retries = fields.Integer(string='Retries', default=2, config_parameter=PREFIX + 'retries')
    der_retry_minutes = fields.Integer(string='Retry minutes', default=30, config_parameter=PREFIX + 'retry_minutes')
    der_precision = fields.Integer(string='Precision', default=2, config_parameter=PREFIX + 'precision')
    der_scheduling = fields.Boolean(string='Scheduling', default=True, config_parameter=PREFIX + 'scheduling')
    der_cleanup = fields.Boolean(string='Cleanup', default=True, config_parameter=PREFIX + 'cleanup')
    der_retain = fields.Boolean(string='Retain', default=False, config_parameter=PREFIX + 'retain')
    der_external = fields.Boolean(string='External', default=False, config_parameter=PREFIX + 'external')
    der_retry = fields.Boolean(string='Retry', default=True, config_parameter=PREFIX + 'retry')
    der_date_format = fields.Char(string='Date format', default='yyyy-mm-dd', config_parameter=PREFIX + 'date_format')
    der_datetime_format = fields.Char(string='Datetime format', default='yyyy-mm-dd hh:mm', config_parameter=PREFIX + 'datetime_format')
    der_style = fields.Many2one('dynamic.excel.report.style', string='Style', config_parameter=PREFIX + 'style')
    der_template = fields.Many2one('mail.template', string='Template', domain=[('model','=','dynamic.excel.report')], config_parameter=PREFIX + 'template')

    def set_values(self):
        if (min(self.der_manual_limit,self.der_scheduled_limit,self.der_attachment_mb,
                self.der_sheets,self.der_rows,self.der_depth,self.der_cron_batch,self.der_batch,
                self.der_retention,self.der_history_days,self.der_retry_minutes) < 1
                or not 1 <= self.der_preview <= self.der_preview_limit <= 100
                or self.der_depth > 10 or self.der_rows > 1048576
                or not 0 <= self.der_precision <= 12 or self.der_retries < 0):
            raise ValidationError(self.env._("Check export, preview and retention limits."))
        return super().set_values()
