import re
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError

from ..services import source
from .settings import options, PREFIX

R = 'dynamic.excel.report'
MANAGER = PREFIX + 'group_manager'


def choices(keys):
    return [(k, k.replace('_', ' ').title()) for k in keys.split()]


PERIOD = choices('none today yesterday this_week last_week this_month last_month this_quarter last_quarter this_year last_year custom')
CALC = choices('sum avg count min max distinct')


def window(model, domain=None, defaults=None, record=None):
    return dict(type='ir.actions.act_window', res_model=model, name=model.split('.')[-1].title(),
                views=[(False,'form')] if record or defaults else [(False,'list'),(False,'form')],
                res_id=record or False, domain=domain or [], context=defaults or {})


class Report(models.Model):
    _name = R
    _description = 'Excel report template'
    _order = 'name, id'

    name = fields.Char(
        required=True, translate=True,
        help="Give this template a recognizable name. It also serves as the worksheet title unless "
             "you override it.",
    )
    code = fields.Char(
        readonly=True, copy=False, default=lambda s: s.env['ir.sequence'].next_by_code(R),
        help="Odoo assigns this reference automatically so you can find the template later.",
    )
    description = fields.Text(translate=True, help="Explain what the report covers and who should use it.")
    active = fields.Boolean(
        default=True,
        help="Archive an unused template to stop generating reports from it.",
    )
    company_id = fields.Many2one(
        'res.company', required=True, default=lambda s: s.env.company, index=True,
        help="Choose the company whose data, logo and contact details the workbook will use.",
    )
    user_id = fields.Many2one(
        'res.users', required=True, default=lambda s: s.env.user, copy=False, index=True,
        help="The owner controls sharing and can schedule the report when there are no shared "
             "editors.",
    )
    file_name = fields.Char(
        default='{report}_{date}',
        help="Enter a filename without the extension, such as Sales_{date}. Available placeholders "
             "are {report}, {date}, {time}, {company}, {user}, {date_from} and {date_to}.",
    )
    sheet_ids = fields.One2many(
        R+'.sheet','report_id', copy=True,
        help="Add a worksheet for each set of data. Drag the rows to change the Excel tab order.",
    )
    style_id = fields.Many2one(
        R+'.style', default=lambda s: options(s.env)['style'] or s.env.ref(PREFIX+'style_green').id,
        help="Apply this style to every worksheet that has no style of its own.",
    )
    shared_user_ids = fields.Many2many(
        'res.users','der_reader',copy=False,
        help="These users can preview and generate the report with their own data permissions.",
    )
    editor_ids = fields.Many2many(
        'res.users','der_editor',copy=False,
        help="These users can change the report design. Remove shared editors before scheduling "
             "delivery.",
    )
    shared_group_ids = fields.Many2many(
        'res.groups','der_read_group',copy=False,
        help="Members can view and generate the report with their own data permissions.",
    )
    edit_group_ids = fields.Many2many(
        'res.groups','der_edit_group',copy=False,
        help="Group members can change the report design. Remove editor groups before scheduling "
             "delivery.",
    )
    favorite_ids = fields.One2many(R+'.favorite','report_id', help="Personal bookmarks for this report.")
    is_favorite = fields.Boolean(
        compute='_stats',
        help="A favourite appears in your personal Favourite Reports list.",
    )
    is_shared = fields.Boolean(
        compute='_shared',search='_search_shared',
        help="Shows whether another owner shared this template with you or one of your groups.",
    )

    @api.depends_context('uid')
    @api.depends('shared_user_ids','editor_ids','shared_group_ids','edit_group_ids','user_id')
    def _shared(self):
        user = self.env.user
        for report in self:
            report.is_shared = report.user_id!=user and bool(
                user in (report.shared_user_ids | report.editor_ids) or
                user.all_group_ids & (report.shared_group_ids | report.edit_group_ids))

    @api.model
    def _search_shared(self,operator,value):
        if operator!='in':
            return NotImplemented
        groups = self.env.user.all_group_ids.ids
        return fields.Domain('user_id','!=',self.env.uid) & fields.Domain.OR([
            fields.Domain('shared_user_ids','in',[self.env.uid]),
            fields.Domain('editor_ids','in',[self.env.uid]),
            fields.Domain('shared_group_ids','in',groups),
            fields.Domain('edit_group_ids','in',groups),
        ])

    schedule_ids = fields.One2many(
        R+'.schedule','report_id',
        help="Review recurring deliveries for this template.",
    )
    history_ids = fields.One2many(
        R+'.history','report_id',
        help="Review past runs, including failed attempts and email status.",
    )
    generation_count = fields.Integer(
        compute='_stats',
        help="Number of generation attempts visible to you, including failures.",
    )
    last_generated_date = fields.Datetime(
        compute='_stats',
        help="Start time of the most recent generation attempt visible to you.",
    )
    schedule_count = fields.Integer(
        compute='_stats',
        help="Number of active delivery schedules visible to you.",
    )
    sheet_count = fields.Integer(
        compute='_stats',
        help="Number of worksheet tabs defined in this template.",
    )

    @api.depends('favorite_ids','sheet_ids','schedule_ids','history_ids')
    @api.depends_context('uid')
    def _stats(self):
        counts = {report.id:(count,stamp) for report,count,stamp in self.env[R+'.history']._read_group(
            [('report_id','in',self.ids)],['report_id'],['__count','create_date:max'])}
        for r in self:
            r.is_favorite = bool(r.favorite_ids)
            r.generation_count,r.last_generated_date = counts.get(r._origin.id,(0,False))
            r.schedule_count = len(r.schedule_ids)
            r.sheet_count = len(r.sheet_ids)

    def write(self, vals):
        protected = {'user_id','company_id','shared_user_ids','editor_ids','shared_group_ids','edit_group_ids','active'}
        if protected.intersection(vals) and not self.env.user.has_group(MANAGER):
            if 'user_id' in vals or any(r.user_id != self.env.user for r in self):
                raise AccessError(self.env._("Only owners and managers can change sharing."))
        return super().write(vals)

    def copy(self, default=None):
        result = super().copy(default)
        for old,new in zip(self,result):
            for sheet,dest in zip(old.sheet_ids,new.sheet_ids,strict=True):
                sheet._copy_rules(dest)
        return result

    def action_favorite(self):
        self.ensure_one()
        self.check_access('read')
        if self.favorite_ids:
            self.favorite_ids.unlink()
        else:
            self.env[R+'.favorite'].create({'report_id': self.id})
        return {'type':'ir.actions.client','tag':'soft_reload'}

    def action_duplicate(self):
        self.ensure_one()
        self.check_access('read')
        return window(R, record=self.copy({'name':self.env._("%s (copy)",self.name),'user_id':self.env.uid}).id)

    def action_history(self):
        return window(R+'.history',[('report_id','=',self.id)])

    def action_schedules(self):
        return window(R+'.schedule',[('report_id','=',self.id)])

    def action_schedule(self):
        return window(R+'.schedule', defaults={'default_report_id':self.id,'default_company_id':self.company_id.id})

    def action_generate(self):
        return dict(window(R+'.wizard', defaults={'default_report_id':self.id}),target='new')

    def action_email(self):
        action = self.action_generate()
        action['context']['default_operation'] = 'email'
        return action

    def action_preview(self):
        self.ensure_one()
        return dict(type='ir.actions.client',tag='ap_dynamic_excel_report_builder.preview',name=self.name,params={'id':self.id})

    @api.model
    def dashboard(self):
        history, schedules = self.env[R+'.history'], self.env[R+'.schedule']
        today = fields.Date.context_today(self)
        recent = history.search([],limit=6)
        due = schedules.search([],order='next_execution',limit=5)
        failed = [('status','=','failed')]
        trend = history._read_group([('create_date','>=',today-timedelta(days=29))],
                                    ['create_date:day','status'],['__count'])
        popular = history._read_group([('report_id','!=',False)],['report_id'],['__count'],order='__count desc',limit=6)
        favorites = [('favorite_ids.user_id','=',self.env.uid)]
        return dict(counts=[self.search_count([]), self.search_count([('user_id','=',self.env.uid)]),
                            sum(n for day,_,n in trend if str(day)[:10]==str(today)), schedules.search_count([]),
                            history.search_count(failed), self.search_count(favorites)],
                    recent=[[h.id,h.name,h.status] for h in recent],
                    failed=[[h.id,h.name,h.error_message] for h in history.search(failed,limit=5)],
                    due=[[s.id,s.name,str(s.next_execution)] for s in due],
                    favorites=[[r.id,r.name,r.code] for r in self.search(favorites,limit=6)],
                    popular=[[r.id,r.name,n] for r,n in popular if r.has_access('read')],
                    trend=[[str(day)[:10],state,n] for day,state,n in trend])


class Favorite(models.Model):
    _name = R+'.favorite'
    _description = 'Personal Excel favourite'
    _rec_name = 'report_id'
    report_id = fields.Many2one(R,required=True,ondelete='cascade')
    user_id = fields.Many2one('res.users',required=True,default=lambda s:s.env.uid,ondelete='cascade')
    _unique_pair = models.Constraint('UNIQUE(report_id,user_id)', 'Already a favourite.')


class Component(models.AbstractModel):
    _name = R+'.component'
    _description = 'Worksheet configuration ownership'

    def write(self,vals):
        parent = 'report_id' if self._name == R+'.sheet' else 'sheet_id'
        if parent in vals and any(item[parent].id != vals[parent] for item in self):
            raise AccessError(self.env._("Components cannot be transferred between templates."))
        return super().write(vals)


class Sheet(models.Model):
    _name = R+'.sheet'
    _inherit = R+'.component'
    _description = 'Excel worksheet'
    _order = 'sequence, id'
    name = fields.Char(
        required=True,
        help="Enter a unique Excel tab name of up to 31 characters. Avoid brackets, slashes, "
             "colons, question marks and asterisks.",
    )
    sequence = fields.Integer(default=10, help="Drag to change the order of worksheet tabs.")
    report_id = fields.Many2one(
        R, required=True,ondelete='cascade',index=True,
        help="The report that contains this worksheet.",
    )
    model_name = fields.Char(
        required=True,
        help="Choose the source records, such as Sales Order (sale.order). Changing the model "
             "resets columns, filters, rules and charts.",
    )
    title = fields.Char(translate=True, help="Override the report name at the top of this worksheet.")
    subtitle = fields.Char(translate=True, help="Add a short explanation below the worksheet title.")
    header = fields.Char(
        help="Add a note above the column headings, such as the department or reporting scope.",
    )
    footer = fields.Char(help="Text to print at the bottom left of each page.")
    domain = fields.Char(
        default='[]',
        help="Combine conditions to select records, such as confirmed orders above a given amount.",
    )
    date_field = fields.Char(
        help="Select the date used to filter records, such as Order Date for sales orders.",
    )
    period = fields.Selection(
        PERIOD,default='none',
        help="Select a rolling period or a custom range. Rolling periods are recalculated each "
             "time the report runs.",
    )
    date_from = fields.Date(
        help="Include records from the beginning of this day in the execution timezone.",
    )
    date_to = fields.Date(help="Include records through the end of this day in the execution timezone.")
    line_ids = fields.One2many(
        R+'.line','sheet_id',copy=True,
        help="Select the columns to export. Drag them into the desired order.",
    )
    condition_ids = fields.One2many(
        R+'.condition','sheet_id',
        help="Apply formatting when a value matches a rule. The first matching rule takes "
             "priority.",
    )
    chart_ids = fields.One2many(
        R+'.chart','sheet_id',
        help="Add Excel charts using visible columns from this worksheet.",
    )
    style_id = fields.Many2one(
        R+'.style',
        help="Override the report style for this worksheet only. Leave blank to inherit the report "
             "style.",
    )
    subtotal = fields.Boolean(
        default=True,
        help="Show a summary after each group using the calculations selected for its columns.",
    )
    grand_total = fields.Boolean(
        default=True,
        help="Add a summary for the whole worksheet using the selected column calculations.",
    )
    record_limit = fields.Integer(
        help="Limit source records before expanding related rows. Use 0 for all matches within the "
             "configured export limit.",
    )
    _unique_name = models.UniqueIndex('(report_id, lower(name))')

    @api.constrains('name','model_name','record_limit')
    def _validate_sheet(self):
        for s in self:
            if (not s.name.strip() or len(s.name)>31 or s.name.casefold()=='history'
                    or re.search(r"[\[\]:*?/\\\x00-\x1f]|^'|'$",s.name)):
                raise ValidationError(self.env._("Invalid Excel worksheet name."))
            if s.record_limit < 0 or s.model_name not in self.env or not source.allowed(self.env[s.model_name]):
                raise ValidationError(self.env._("Check the source model and record limit."))

    @api.onchange('model_name')
    def _reset(self):
        if self._origin and self.model_name != self._origin.model_name:
            self.update(dict(line_ids=[fields.Command.clear()],condition_ids=[fields.Command.clear()],
                             chart_ids=[fields.Command.clear()],domain='[]',date_field=False,period='none'))
            return {'warning':dict(title=self.env._("New data source"),message=self.env._("Columns, charts and filters were reset."))}

    @api.model
    def sources(self):
        if not self.env.user.has_group(PREFIX+'group_user'):
            raise AccessError(self.env._("Report access required."))
        return sorted([[n,str(self.env[n]._description)] for n in self.env if source.allowed(self.env[n])])

    @api.model
    def available_fields(self, model):
        if not self.env.user.has_group(PREFIX+'group_user') or model not in self.env or not source.allowed(self.env[model]):
            raise AccessError(self.env._("Unavailable model."))
        result = []
        for key, desc in self.env[model].fields_get(attributes=['type','string']).items():
            try:
                source.resolve(self.env[model],key,1)
            except AccessError:
                continue
            result.append([key,desc['string'],desc['type']])
        return result

    def action_clear(self):
        self.check_access('write')
        self.with_context(active_test=False).chart_ids.unlink()
        self.with_context(active_test=False).condition_ids.unlink()
        self.line_ids.unlink()
        return {'type':'ir.actions.client','tag':'soft_reload'}

    def action_duplicate(self):
        self.ensure_one()
        self.check_access('write')
        names = {name.casefold() for name in self.report_id.sheet_ids.mapped('name')}
        index = 2
        while (candidate := f'{self.name[:24]} ({index})').casefold() in names:
            index += 1
        self.copy({'name':candidate})

    def _copy_rules(self, dest):
        self = self.with_context(active_test=False)
        mapping = dict(zip(self.line_ids.ids,dest.line_ids.ids,strict=True))
        for rule in self.condition_ids:
            rule.copy(dict(sheet_id=dest.id,line_id=mapping[rule.line_id.id]))
        for chart in self.chart_ids:
            chart.copy(dict(sheet_id=dest.id,category_id=mapping[chart.category_id.id],
                            value_ids=[fields.Command.set([mapping[i] for i in chart.value_ids.ids])]))

    def copy(self, default=None):
        result = super().copy(default)
        for old,new in zip(self,result):
            old._copy_rules(new)
        return result


class Line(models.Model):
    _name = R+'.line'
    _inherit = R+'.component'
    _description = 'Excel column'
    _order = 'sequence, id'
    sheet_id = fields.Many2one(
        R+'.sheet',required=True,ondelete='cascade',index=True,
        help="The worksheet containing this column.",
    )
    model_name = fields.Char(related='sheet_id.model_name', help="Source model used by the field picker.")
    sequence = fields.Integer(default=10, help="Drag to change the column order from left to right.")
    field_path = fields.Char(
        required=True,
        help="Select a field or follow a relationship, such as Customer → Country → Name.",
    )
    name = fields.Char(
        string='Column heading',translate=True,
        help="Enter the heading to display in Excel. Leave blank to use the Odoo field label.",
    )
    field_type = fields.Char(
        compute='_field_type',
        help="The Odoo field type determines which calculations and formats are available.",
    )

    @api.depends('field_path','model_name')
    def _field_type(self):
        depth = options(self.env)['depth']
        for line in self:
            line.field_type = False
            if line.model_name in self.env and line.field_path:
                try:
                    line.field_type = source.resolve(self.env[line.model_name],line.field_path,depth)[-1].type
                except (AccessError,ValidationError):
                    line.field_type = self.env._("Unavailable")

    visible = fields.Boolean(
        default=True,
        help="Clear to omit this column from preview and export. Charts and rules need visible "
             "columns.",
    )
    width = fields.Integer(help='Set the width in characters from 1 to 255. Use 0 to size the column automatically.')
    alignment = fields.Selection(
        choices('left center right'),
        help="Choose how values sit horizontally in the cell. Leave blank for Excel’s default "
             "alignment.",
    )
    precision = fields.Integer(
        default=lambda s:options(s.env)['precision'],
        help="Choose 0 to 12 decimal places for decimal values. A custom number format overrides "
             "this setting.",
    )
    number_format = fields.Char(
        help="Enter an Excel format such as #,##0.00 or dd/mm/yyyy. Leave blank to use the default "
             "format.",
    )
    wrap = fields.Boolean(
        help="Display long text on multiple lines within a cell. Increase the style’s row height "
             "if text is clipped.",
    )
    calculation = fields.Selection(
        CALC,
        help="Select a summary for this column. Count skips blanks, Distinct counts unique values, "
             "and Sum and Avg require numbers.",
    )
    display_mode = fields.Selection(
        choices('name comma newline rows count'),default='name',required=True,
        help="Choose how to show related records. Use Rows on fields from the same collection to "
             "keep line items aligned.",
    )
    group_order = fields.Integer(
        help="Enter 1 for the outermost group, 2 for the next level, or 0 for no grouping. Use a "
             "stored field on the source model.",
    )
    bucket = fields.Selection(
        choices('day week month quarter year'),
        help="Group a date or time field by day, week, month, quarter or year. Set a group order "
             "first.",
    )
    sort_order = fields.Integer(
        help="Enter 1 for the first sort key within groups, 2 for the next, or 0 to skip sorting "
             "by this column.",
    )
    descending = fields.Boolean(help="Sort this field from highest to lowest, newest to oldest or Z to A.")

    @api.constrains('field_path','sheet_id','precision','width','group_order','sort_order')
    def _check_column(self):
        for line in self:
            if line.model_name not in self.env:
                raise ValidationError(self.env._("Select an installed model."))
            source.resolve(self.env[line.model_name],line.field_path,options(self.env)['depth'])
            if not 0 <= line.width <= 255 or not 0 <= line.precision <= 12 or min(line.group_order,line.sort_order)<0:
                raise ValidationError(self.env._("Check width, precision and priorities."))

    @api.onchange('field_path')
    def _label(self):
        if self.field_path and self.model_name:
            field = source.resolve(self.env[self.model_name],self.field_path,options(self.env)['depth'])[-1]
            self.name = field.get_description(self.env,['string'])['string']


class Rule(models.Model):
    _name = R+'.condition'
    _inherit = R+'.component'
    _description = 'Excel conditional format'
    _order = 'sequence,id'
    sheet_id = fields.Many2one(
        R+'.sheet',required=True,ondelete='cascade',
        help="The worksheet where this rule applies.",
    )
    sequence = fields.Integer(
        default=10,
        help="Drag rules into priority order. Excel uses the first matching rule for each cell.",
    )
    active = fields.Boolean(default=True, help="Turn off this rule without deleting its configuration.")
    name = fields.Char(required=True, help="Give the rule a recognizable name, such as High value sales.")
    line_id = fields.Many2one(
        R+'.line',required=True,ondelete='cascade',
        help="Select the visible column whose value determines whether this rule applies.",
    )
    operator = fields.Selection(
        choices('equal unequal above at_least below at_most between contains empty filled before after'),required=True,
        help="Choose how to test the selected value. Between includes both endpoints.",
    )
    value = fields.Char(
        help="Enter a comparison value in the column’s data type. Use YYYY-MM-DD for dates. Empty "
             "and Filled need no value.",
    )
    second_value = fields.Char(
        help="Enter the upper bound for Between. The first value is the lower bound.",
    )
    background = fields.Char(default='#FFF1C2', help="Fill colour for matching cells.")
    foreground = fields.Char(default='#734900', help="Text colour for matching cells.")
    bold = fields.Boolean(help="Make matching text bold.")
    italic = fields.Boolean(help="Italicize matching text.")
    whole_row = fields.Boolean(
        help="Highlight every column in the matching data row. Leave off to highlight only the "
             "tested cell.",
    )


    @api.constrains('line_id','sheet_id')
    def _check_sheet(self):
        for rule in self:
            if rule.line_id.sheet_id != rule.sheet_id:
                raise ValidationError(self.env._("Choose a column on the same sheet."))


class Chart(models.Model):
    _name = R+'.chart'
    _inherit = R+'.component'
    _description = 'Native Excel chart'
    _order = 'sequence,id'
    sheet_id = fields.Many2one(
        R+'.sheet',required=True,ondelete='cascade',
        help="The worksheet that supplies the chart data.",
    )
    sequence = fields.Integer(default=10, help="Drag to change the order of charts in the workbook.")
    active = fields.Boolean(default=True, help="Include this chart in the exported workbook.")
    name = fields.Char(required=True, help="Enter the title to display above the chart.")
    chart_type = fields.Selection(
        choices('bar column pie line doughnut'),required=True,default='column',
        help="Choose how to display the data. Pie and doughnut charts require one numeric measure.",
    )
    category_id = fields.Many2one(
        R+'.line',required=True,ondelete='cascade',
        help="Choose a label for each category, such as Customer or Salesperson.",
    )
    value_ids = fields.Many2many(
        R+'.line',required=True,
        help="Choose visible numeric columns to plot, such as Total Amount or Quantity.",
    )
    aggregation = fields.Selection(
        CALC,
        help="Combine records with the same category, for example by summing sales per customer. "
             "Leave blank to plot individual rows.",
    )
    position = fields.Selection(
        choices('below right'),default='below',required=True,
        help="Place the chart below the report or to the right of its columns.",
    )
    start_row = fields.Integer(
        help="Earliest row for the chart, counting from 0. The chart may move down to leave room "
             "for data or other charts.",
    )
    start_column = fields.Integer(
        help="Earliest column for the chart, counting from 0 for column A. Right-side charts start "
             "beyond the data.",
    )
    width = fields.Integer(default=560, help="Chart width in pixels, from 200 to 4,000.")
    height = fields.Integer(default=320, help="Chart height in pixels, from 150 to 4,000.")
    color = fields.Char(
        default='#167E69',
        help="Choose the first series colour for bar, column and line charts.",
    )
    legend = fields.Boolean(default=True, help="Show a key identifying the chart series or categories.")
    labels = fields.Boolean(help="Show numeric values directly on the chart.")


    @api.constrains('category_id','value_ids','sheet_id','width','height')
    def _check_chart(self):
        for chart in self:
            if not chart.value_ids or (chart.category_id | chart.value_ids).sheet_id != chart.sheet_id:
                raise ValidationError(self.env._("Select measures and a category on this sheet."))
            if not 200 <= chart.width <= 4000 or not 150 <= chart.height <= 4000:
                raise ValidationError(self.env._("Check chart dimensions."))


class Style(models.Model):
    _name = R+'.style'
    _description = 'Excel style'
    name = fields.Char(
        required=True,translate=True,
        help="Choose a name that report designers will recognize when selecting a style.",
    )
    background = fields.Char(
        default='#136B60',
        help="Set the column heading background, worksheet tab colour and title text colour.",
    )
    foreground = fields.Char(
        default='#FFFFFF',
        help="Choose a text colour that contrasts with the column heading background.",
    )
    alternate = fields.Char(
        default='#EAF6F3',
        help="Fill every other data row and summary rows with this colour.",
    )
    body_color = fields.Char(default='#243348', help="Text colour for data cells.")
    font = fields.Char(
        default='Calibri',
        help="Enter a font family available on the computer that opens the workbook.",
    )
    header_size = fields.Integer(default=11, help="Font size of column headings in points.")
    body_size = fields.Integer(default=10, help="Font size of data cells in points.")
    bold = fields.Boolean(default=True, help="Use bold text for column headings.")
    italic = fields.Boolean(help="Italicize column headings.")
    border = fields.Boolean(help="Draw borders around column headings and data cells.")
    alignment = fields.Selection(
        choices('left center right'),default='left',
        help="Set the horizontal alignment of column headings.",
    )
    vertical = fields.Selection(
        choices('top vcenter bottom'),default='vcenter',
        help="Set the vertical alignment of column headings.",
    )
    header_height = fields.Integer(
        default=26,
        help="Height of the column heading row in points, from 1 to 409.",
    )
    row_height = fields.Integer(
        default=19,
        help="Height of data rows in points, from 1 to 409. Increase it for wrapped text.",
    )
    wrap = fields.Boolean(default=True, help="Allow long column headings to span multiple lines.")
    logo = fields.Boolean(
        default=True,
        help="Show the report company’s logo beside the title on sheets with at least two columns.",
    )
    company_details = fields.Boolean(
        default=True,
        help="Include the company address, email and phone below its name.",
    )
    yes_label = fields.Char(
        default='Yes',translate=True,
        help="Text for true values, such as Yes. Clear either label to keep native Excel Boolean "
             "values.",
    )
    no_label = fields.Char(
        default='No',translate=True,
        help="Text for false values, such as No. Clear either label to keep native Excel Boolean "
             "values.",
    )
    currency_format = fields.Char(
        default='#,##0.00',
        help="Excel format for monetary values, such as #,##0.00. This does not convert "
             "currencies.",
    )
    freeze = fields.Boolean(
        default=True,
        help="Keep the column headings and the rows above them visible while scrolling down.",
    )
    freeze_columns = fields.Integer(
        help="Number of columns to keep visible on the left while scrolling. Use 0 to freeze none.",
    )
    autofilter = fields.Boolean(
        default=True,
        help="Add filter menus to the column headings in Excel when there are data rows.",
    )
    gridlines = fields.Boolean(help="Show Excel gridlines on the worksheet.")
    landscape = fields.Boolean(default=True, help="Print in landscape orientation. Clear for portrait.")
    paper = fields.Selection(
        [('9','A4'),('1','Letter'),('8','A3')],default='9',
        help="Choose the paper size for printing this worksheet.",
    )
    scale = fields.Integer(
        help="Enter a print scale from 10 to 400 percent, or 0 to fit the worksheet to one page "
             "across.",
    )
    repeat = fields.Boolean(default=True, help="Repeat the column headings on each printed page.")
    margin = fields.Float(default=0.4, help="Set the same print margin in inches on all four sides.")
    page_numbers = fields.Boolean(
        default=True,
        help="Print the current page number and total page count in the footer.",
    )


class Samples(models.Model):
    _inherit = R

    def action_samples(self):
        """Create private copies only for installed and readable sources."""
        specs = [
            ('Customer contacts','res.partner','name email phone city state_id country_id company_id'),
            ('Company details','res.company','name email phone city country_id currency_id'),
            ('Monthly sales','sale.order','name partner_id date_order user_id amount_untaxed amount_tax amount_total state'),
            ('Outstanding invoices','account.move','name partner_id invoice_date invoice_date_due amount_total amount_residual payment_state'),
            ('Purchase analysis','purchase.order','name partner_id date_order amount_total state'),
            ('Product stock','stock.quant','product_id location_id quantity reserved_quantity'),
            ('Employee details','hr.employee','name work_email department_id job_id'),
            ('CRM pipeline','crm.lead','name stage_id user_id expected_revenue probability'),
        ]
        created = self.browse()
        for title,model,keys in specs:
            if model not in self.env or not source.allowed(self.env[model]):
                continue
            try:
                lines = []
                for i,key in enumerate(keys.split(),1):
                    field = source.resolve(self.env[model],key,1)[0]
                    lines.append(fields.Command.create(dict(field_path=key,sequence=i,
                        name=field.get_description(self.env,['string'])['string'])))
            except AccessError:
                continue
            sheet = dict(name=title,model_name=model,line_ids=lines)
            if model=='sale.order':
                sheet.update(period='this_month',date_field='date_order')
            if model=='account.move':
                sheet.update(domain="[('move_type','=','out_invoice'),('state','=','posted'),('amount_residual','>',0)]")
            created |= self.create(dict(name=title,sheet_ids=[fields.Command.create(sheet)]))
        return window(R,[('id','in',created.ids)])
