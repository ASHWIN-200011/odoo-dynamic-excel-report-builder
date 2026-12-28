import re
from datetime import datetime, timedelta, time
from time import monotonic
from zoneinfo import ZoneInfo, available_timezones

from dateutil.relativedelta import relativedelta
from markupsafe import escape

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools.binary import BinaryBytes
from odoo.tools import email_normalize

from .report import R, PERIOD, MANAGER, choices, window
from .settings import options, PREFIX
from ..services import source, workbook

UTC = ZoneInfo('UTC')


def local_slot(day, hour, timezone):
    local = datetime.combine(day,time.min,ZoneInfo(timezone)) + timedelta(minutes=round(hour*60))
    return local.astimezone(UTC).replace(tzinfo=None)


def next_slot(schedule, now):
    day = schedule.start_date
    if schedule.frequency=='weekly':
        day += timedelta(days=(int(schedule.weekday)-day.weekday())%7)
    months = {'monthly':1,'quarterly':3,'yearly':12}.get(schedule.frequency)
    if schedule.frequency=='yearly':
        day = day.replace(day=1,month=schedule.month)
    if months:
        day = day.replace(day=1)
    step = schedule.interval_number
    delta = relativedelta(months=months*step) if months else timedelta(days=step*(7 if schedule.frequency=='weekly' else 1))
    while True:
        target = day + relativedelta(day=schedule.month_day) if months else day
        slot = local_slot(target,schedule.hour,schedule.timezone)
        if target>=schedule.start_date and slot>now:
            return slot if not schedule.end_date or target<=schedule.end_date else False
        day += delta


def recipients(obj,opts):
    users = obj.recipient_user_ids
    if any(u.share or not u.active or obj.company_id not in u.company_ids for u in users):
        raise AccessError(obj.env._("Choose active internal users in this company."))
    if obj.partner_ids and not (opts['external'] and obj.env.user.has_group(MANAGER)):
        raise AccessError(obj.env._("External delivery requires manager approval in Settings."))
    for user in users:
        report = obj.report_id.with_user(user).with_context({},allowed_company_ids=[obj.company_id.id])
        if not report.has_access('read'):
            raise AccessError(obj.env._("Share the report with each internal recipient before delivery."))
    partners = users.partner_id | obj.partner_ids
    partners.check_access('read')
    if not partners or any(not email_normalize(p.email or '') for p in partners):
        raise ValidationError(obj.env._("Choose recipients with valid email addresses."))
    return sorted({email_normalize(p.email) for p in partners})


class Report(models.Model):
    _inherit = R

    def _execution(self, timezone=None):
        self.ensure_one()
        self.check_access('read')
        if (not self.active or self.company_id not in self.env.companies or not self.env.user.active
                or not self.env.user.has_group(PREFIX+'group_user')
                or not (self.env.is_admin() or self.env.user.has_group('base.group_allow_export'))):
            raise AccessError(self.env._("Check report, company and export permissions."))
        return self.with_context({},allowed_company_ids=[self.company_id.id],lang=self.env.lang,
                                 tz=timezone or self.env.user.tz or 'UTC')

    def _jobs(self,opts,wizard=None,preview=0,scheduled=False):
        sheets = self.sheet_ids
        if wizard and wizard.worksheet_ids:
            if wizard.report_id!=self or wizard.worksheet_ids-sheets:
                raise AccessError(self.env._("Invalid worksheet selection."))
            sheets = sheets & wizard.worksheet_ids
        if not sheets or len(sheets)>opts['sheets']:
            raise ValidationError(self.env._("Check the number of worksheets."))
        jobs = []
        limit = opts['scheduled_limit' if scheduled else 'manual_limit']
        for sheet in sheets:
            plan = source.prepare(sheet,opts,wizard)
            total = plan['model'].search_count(plan['domain'])
            size = min(total,sheet.record_limit or total)
            if preview:
                size = min(size,preview)
            elif size>limit:
                raise ValidationError(self.env._("Source record limit exceeded. Narrow the filters."))
            plan.update(total=total,size=size,limit=opts['rows'],
                        grand_label=self.env._("Grand total"),empty_label=self.env._("(Empty)"),
                        date_format=opts['date_format'],datetime_format=opts['datetime_format'])
            style = sheet.style_id or self.style_id or self.env.ref(PREFIX+'style_green')
            jobs.append((sheet,plan,source.rows(plan,size,opts),style))
        return jobs

    def preview_data(self,limit=0,wizard_id=False):
        r = self._execution()
        opts = options(r.env)
        limit = min(opts['preview_limit'],max(1,int(limit or opts['preview'])),100)
        wizard = r.env[R+'.wizard'].browse(wizard_id).exists() if wizard_id else None
        if wizard_id:
            if not wizard:
                raise UserError(r.env._("This preview has expired. Open Run with filters again."))
            wizard.check_access('read')
            if wizard.report_id != r or wizard.operation != 'preview':
                raise AccessError(r.env._("Invalid preview."))
        data = []
        for sheet,plan,rows,style in r._jobs(opts,wizard,limit):
            from itertools import islice
            data.append(workbook.preview(sheet,plan,islice(rows,limit),style))
        return dict(name=r.name,company=r.company_id.name,sheets=data,limit=limit)

    def action_download(self,wizard_id=False):
        if wizard_id:
            wizard = self.env[R+'.wizard'].browse(wizard_id).exists()
            wizard.check_access('read')
            if not wizard or wizard.report_id!=self or wizard.operation!='preview':
                raise AccessError(self.env._("Invalid preview."))
            return self._run(wizard=wizard)[1]
        return self._run()[1]

    def _run(self,wizard=None,schedule=None):
        r = self._execution(schedule.timezone if schedule else None)
        env, company = r.env, r.company_id
        opts = options(env)
        delivery = schedule or (wizard if wizard and wizard.operation=='email' else None)
        mode = 'scheduled' if schedule else 'email' if delivery else 'download'
        start = monotonic()
        now = fields.Datetime.now()
        # Audit rows have no user create/write grants. Never elevate source reads.
        log = env[R+'.history'].sudo().create(dict(name=r.name,user_id=env.uid,company_id=company.id,
            report_id=r.id,schedule_id=schedule.id if schedule else False,mode=mode,status='processing'))
        try:
            with env.cr.savepoint():
                addresses = recipients(delivery,opts) if delivery else []
                jobs = r._jobs(opts,wizard,scheduled=bool(schedule))
                stamp = fields.Datetime.context_timestamp(r,now)
                meta = dict(name=r.name,company=company.name,logo=company.logo.content if company.logo else None,
                            details=' · '.join(filter(None,[company.partner_id.contact_address,company.email,company.phone])),
                            generated=f'{env.user.name} · {stamp:%Y-%m-%d %H:%M %Z}')
                data = workbook.render(jobs,meta,opts)
                if len(data)>opts['attachment_mb']*1048576:
                    raise ValidationError(env._("Workbook exceeds the attachment size limit."))
                name = (wizard and wizard.file_name) or r.file_name or r.name
                bounds = jobs[0][1]['period'].split(' – ')
                for key,val in dict(report=r.name,date=str(stamp.date()),time=stamp.strftime('%H%M'),
                                    company=company.name,user=env.user.name,date_from=bounds[0],date_to=bounds[-1]).items():
                    name = name.replace('{'+key+'}',val)
                name = re.sub(r'[^\w .-]','_',name)[:150].removesuffix('.xlsx')+'.xlsx'
                vals = dict(status='success',file_name=name,file_size=len(data),worksheet_count=len(jobs),
                            source_count=sum(j[1]['size'] for j in jobs),row_count=sum(j[1]['exported'] for j in jobs),
                            seconds=monotonic()-start,end_date=fields.Datetime.now())
                if opts['retain'] or delivery:
                    attachment = env['ir.attachment'].sudo().create(dict(name=name,raw=data,
                        res_model=log._name,res_id=log.id,res_field='archive_file',public=False))
                    vals.update(attachment_id=attachment.id,expires=now+timedelta(days=opts['retention'] if opts['retain'] else 1))
                if delivery:
                    subject,body = delivery.subject or r.name, escape(delivery.body or r.name)
                    template = delivery.template_id
                    if template:
                        template.check_access('read')
                        if template.model!=R:
                            raise ValidationError(env._("Use a report email template."))
                        subject = template._render_field('subject',[r.id])[r.id]
                        body = template._render_field('body_html',[r.id])[r.id]
                    mail = env['mail.mail'].sudo().create(dict(subject=subject,body_html=body,
                        email_from=env.user.email_formatted,email_to=','.join(addresses),
                        attachment_ids=[fields.Command.link(attachment.id)],auto_delete=False))
                    vals.update(mail_id=mail.id,recipient_summary=', '.join(addresses))
                    action = notice(env._("Workbook queued for delivery."))
                else:
                    action = env[R+'.wizard']._download(r,name,data)
                log.write(vals)
                return True,action
        except Exception as exc:
            reason = str(exc)[:300] if isinstance(exc,ValidationError) else env._("Generation failed. Check access, report settings and recipients.")
            log.write(dict(status='failed',error_message=reason,seconds=monotonic()-start,end_date=fields.Datetime.now()))
            return False,notice(reason,True)


def notice(message,failed=False):
    return dict(type='ir.actions.client',tag='display_notification',
                params=dict(message=message,type='danger' if failed else 'success',sticky=failed))


class Delivery(models.AbstractModel):
    _name = R+'.delivery'
    _description = 'Workbook delivery options'
    recipient_user_ids = fields.Many2many(
        'res.users',domain=[('share','=',False)],
        help="Select active internal users who have access to this report and its company. "
             "Everyone receives the workbook generated with the sender’s access.",
    )
    partner_ids = fields.Many2many(
        'res.partner',string='External recipients',
        help="Send a copy to contacts outside the internal user list. This requires manager rights "
             "and external delivery enabled in Settings.",
    )
    subject = fields.Char(help="Enter the email subject to use when no template is selected.")
    body = fields.Text(help="Enter the message that accompanies the workbook when no template is selected.")
    template_id = fields.Many2one(
        'mail.template',domain=[('model','=',R)],default=lambda s:options(s.env)['template'] or False,
        help="Use a report email template to replace both the subject and message. Recipients "
             "still come from this form.",
    )


class Wizard(models.TransientModel):
    _name = R+'.wizard'
    _inherit = R+'.delivery'
    _description = 'Run Excel report'
    report_id = fields.Many2one(
        R,required=True,
        help="The saved template used for this run. These overrides leave the template unchanged.",
    )
    company_id = fields.Many2one(
        related='report_id.company_id',
        help="Data and company details come from the company assigned to the report.",
    )
    worksheet_ids = fields.Many2many(
        R+'.sheet',
        help="Select the sheets to include or leave blank to run all worksheets.",
    )
    period = fields.Selection(
        PERIOD,
        help="Leave blank to keep each worksheet’s period. Choose None to remove date filtering "
             "for this run.",
    )
    date_from = fields.Date(help="Include records from the beginning of this date on each selected sheet.")
    date_to = fields.Date(help="Include records through the end of this date on each selected sheet.")
    additional_domain = fields.Char(
        default='[]',
        help="Narrow the saved filters for this run. Use fields that exist on every selected "
             "worksheet’s model.",
    )
    model_name = fields.Char(
        compute='_model',
        help="The first selected worksheet supplies the fields shown in the filter builder.",
    )
    file_name = fields.Char(
        help="Override the filename for this run. Leave blank to use the template filename.",
    )
    operation = fields.Selection(
        choices('preview download email'),default='download',required=True,
        help="Preview a sample, download the workbook or queue an email with the workbook "
             "attached.",
    )
    payload = fields.Binary(
        attachment=False,readonly=True,
        help="Temporary workbook generated for this download.",
    )

    @api.depends('report_id','worksheet_ids')
    def _model(self):
        for w in self:
            w.model_name = (w.worksheet_ids or w.report_id.sheet_ids)[:1].model_name

    def action_run(self):
        self.ensure_one()
        self.check_access('read')
        if self.operation=='preview':
            action = self.report_id.action_preview()
            action['params']['wizard'] = self.id
            return action
        return self.report_id._run(self)[1]

    @api.model
    def _download(self,report,name,data):
        transient = self.create(dict(report_id=report.id,file_name=name,payload=BinaryBytes(data,filename=name)))
        return dict(type='ir.actions.act_url',target='download',
                    url=f'/web/content/{self._name}/{transient.id}/payload?download=true&filename_field=file_name')


class History(models.Model):
    _name = R+'.history'
    _description = 'Excel generation history'
    _order = 'id desc'
    name = fields.Char(required=True, help="Report name at the time of generation.")
    user_id = fields.Many2one(
        'res.users',required=True,index=True,
        help="The user whose data permissions applied when the workbook was generated.",
    )
    company_id = fields.Many2one(
        'res.company',required=True,index=True,
        help="The company used to generate this workbook.",
    )
    report_id = fields.Many2one(
        R,index=True,
        help="Open the current template for this run. It may have changed since generation.",
    )
    schedule_id = fields.Many2one(
        R+'.schedule',
        help="The recurring schedule that triggered this run, if any.",
    )
    mode = fields.Selection(
        choices('download email scheduled'),
        help="Shows whether the run was a download, manual email or scheduled delivery.",
    )
    status = fields.Selection(
        choices('pending processing success failed'),
        help="Result of workbook generation. Check Email Status separately for the delivery "
             "result.",
    )
    end_date = fields.Datetime(help="Time the generation attempt finished.")
    seconds = fields.Float(help="Time spent generating the workbook and preparing delivery, in seconds.")
    source_count = fields.Integer(
        help="Number of source records selected across worksheets before expanding related rows.",
    )
    row_count = fields.Integer(
        help="Number of exported data rows, excluding headings and totals. Related records can "
             "produce multiple rows per source record.",
    )
    worksheet_count = fields.Integer(help="Number of worksheet tabs generated in this workbook.")
    file_name = fields.Char(help="Name of the generated XLSX file after resolving filename placeholders.")
    file_size = fields.Integer(help="Size of the generated XLSX file in bytes.")
    archive_file = fields.Binary(groups='base.group_system', help="Stored copy of the generated workbook.")
    attachment_id = fields.Many2one(
        'ir.attachment',groups='base.group_system',
        help="Private attachment used for retained downloads or email delivery.",
    )
    has_file = fields.Boolean(
        compute='_has_file',compute_sudo=True,
        help="Indicates whether a retained workbook exists and has not expired.",
    )

    @api.depends('attachment_id','expires')
    def _has_file(self):
        for entry in self:
            entry.has_file = bool(entry.attachment_id and entry.expires > fields.Datetime.now())

    expires = fields.Datetime(
        index=True,
        help="After this time, the original file can no longer be downloaded from history.",
    )
    mail_id = fields.Many2one('mail.mail', help="Odoo mail queue entry associated with this run.")
    email_status = fields.Selection(
        related='mail_id.state',store=True,
        help="Current state of the outgoing message. Queued messages are waiting for the mail "
             "server.",
    )
    recipient_summary = fields.Char(help="Email addresses selected when the message was queued.")
    error_message = fields.Text(
        help="Reason the generation attempt failed. Review the report settings and permissions "
             "before retrying.",
    )

    def _owner(self):
        self.ensure_one()
        self.check_access('read')
        if self.user_id!=self.env.user or not self.has_file:
            raise AccessError(self.env._("File unavailable or expired."))
        self.report_id._execution()

    def action_download(self):
        self._owner()
        return self.env[R+'.wizard']._download(self.report_id,self.file_name,self.sudo().attachment_id.raw.content)

    def action_retry(self):
        self._owner()
        if self.email_status=='exception' and self.sudo().mail_id.attachment_ids == self.sudo().attachment_id:
            self.mail_id.sudo().action_retry()
            return notice(self.env._("Email requeued."))

    def action_regenerate(self):
        self.check_access('read')
        return self.report_id.action_generate()

    @api.model
    def _cleanup(self):
        opts = options(self.env)
        if opts['cleanup']:
            now = fields.Datetime.now()
            for h in self.search([('expires','<=',now),('attachment_id','!=',False)],limit=100):
                if h.mail_id.state!='outgoing':
                    h.attachment_id.unlink()
            self.search([('create_date','<',now-timedelta(days=opts['history_days'])),
                         ('attachment_id','=',False)],limit=200).unlink()


class Schedule(models.Model):
    _name = R+'.schedule'
    _inherit = R+'.delivery'
    _description = 'Scheduled Excel email'
    name = fields.Char(
        required=True,
        help="Choose a recognizable schedule name, such as Monday sales summary.",
    )
    report_id = fields.Many2one(
        R,required=True,ondelete='cascade',
        help="Select an active report you own with no shared editors. Read-only sharing is "
             "allowed.",
    )
    active = fields.Boolean(
        default=True,
        help="Clear to pause scheduled delivery and disable manual runs from this schedule.",
    )
    user_id = fields.Many2one(
        'res.users',required=True,default=lambda s:s.env.user,
        help="The schedule runs with this user’s data permissions. Create schedules under your own "
             "account.",
    )
    company_id = fields.Many2one(
        'res.company',required=True,default=lambda s:s.env.company,
        help="Select the same company as the report. The execution user must have access to it.",
    )
    timezone = fields.Selection(
        [(z,z) for z in sorted(available_timezones())],required=True,default=lambda s:s.env.user.tz or 'UTC',
        help="Local timezone used for delivery time and rolling report periods.",
    )
    frequency = fields.Selection(
        choices('daily weekly monthly quarterly yearly'),default='monthly',required=True,
        help="Choose how often delivery repeats. Use the interval to skip periods.",
    )
    interval_number = fields.Integer(
        required=True,default=1,
        help="Enter 1 to 365. For example, Weekly with an interval of 2 runs every other week.",
    )
    hour = fields.Float(
        default=8,
        help="Enter the local delivery time in 24-hour format, such as 08:30. Processing starts on "
             "the next scheduler check.",
    )
    weekday = fields.Selection(
        [(str(i),d) for i,d in enumerate('Monday Tuesday Wednesday Thursday Friday Saturday Sunday'.split())],default='0',required=True,
        help="Select the day of the week for weekly delivery.",
    )
    month_day = fields.Integer(
        default=1,
        help="Enter 1 to 31. If the month is shorter, delivery falls on its last day.",
    )
    month = fields.Integer(
        default=1,
        help="Enter the month for yearly delivery, from 1 for January to 12 for December.",
    )
    start_date = fields.Date(
        default=fields.Date.context_today,required=True,
        help="Earliest date for delivery and starting point for the repeat interval.",
    )
    end_date = fields.Date(
        help="Last date on which delivery is allowed. Leave blank to continue indefinitely.",
    )
    next_execution = fields.Datetime(
        compute='_next',store=True,readonly=False,index=True,
        help="Next planned run, shown in your Odoo user timezone.",
    )
    last_execution = fields.Datetime(
        readonly=True,
        help="Time of the latest recorded run, including manual Run now attempts.",
    )
    last_success = fields.Datetime(
        readonly=True,
        help="Most recent time the workbook was generated and queued successfully.",
    )
    last_status = fields.Selection(
        choices('success failed'),
        help="Result of the latest recorded run. Check Email History to confirm delivery.",
    )
    failure_count = fields.Integer(
        help="Consecutive unsuccessful runs since the last successful generation.",
    )
    last_error = fields.Char(help="Review this message to diagnose the most recent failed run.")
    history_ids = fields.One2many(
        R+'.history','schedule_id',
        help="View generation attempts and email queue status for this schedule.",
    )

    @api.depends('start_date','end_date','timezone','frequency','interval_number','hour','weekday','month_day','month')
    def _next(self):
        for s in self:
            if not (1<=s.interval_number<=365 and 0<=s.hour<24 and 1<=s.month_day<=31 and 1<=s.month<=12):
                raise ValidationError(self.env._("Check scheduling interval, time and calendar day."))
            s.next_execution = next_slot(s,fields.Datetime.now()) if s.start_date and s.timezone else False

    @api.constrains('user_id','company_id','report_id','end_date','start_date')
    def _check_owner(self):
        for s in self:
            if s.user_id!=s.env.user or s.company_id!=s.report_id.company_id or s.end_date and s.end_date<s.start_date:
                raise ValidationError(self.env._("Schedule as yourself in the report company with valid dates."))

    def write(self,vals):
        if not self.env.su and any(s.user_id!=self.env.user for s in self):
            if set(vals)!={'active'} or vals['active']:
                raise AccessError(self.env._("Only the executing user may modify delivery."))
        return super().write(vals)

    def _send(self):
        self.ensure_one()
        self.check_access('write')
        r = self.report_id
        if (not self.active or not options(self.env)['scheduling'] or self.user_id!=self.env.user or r.user_id!=self.env.user
                or r.editor_ids or r.edit_group_ids or r.company_id!=self.company_id):
            raise AccessError(self.env._("Schedule a personally owned template without shared editors."))
        return r._run(schedule=self)

    def action_now(self):
        self.ensure_one()
        self.check_access('write')
        if not self.active or not self.try_lock_for_update():
            raise UserError(self.env._("Already processing."))
        ok,action = self._send()
        self._finish(ok,False)
        return action

    def action_test(self):
        self.ensure_one()
        self.check_access('write')
        if not self.try_lock_for_update():
            raise UserError(self.env._("Already processing."))
        return self._send()[1]

    def _finish(self,ok,advance=True):
        now = fields.Datetime.now()
        vals = dict(last_execution=now,last_status='success' if ok else 'failed',
                    last_error=False if ok else self.env._("Check template, permissions and recipients."),
                    failure_count=0 if ok else self.failure_count+1)
        if ok:
            vals['last_success'] = now
        if advance:
            opts = options(self.env)
            retry = not ok and opts['retry'] and vals['failure_count']<=opts['retries']
            vals['next_execution'] = now+timedelta(minutes=max(1,opts['retry_minutes'])) if retry else next_slot(self,now)
            if not vals['next_execution']:
                vals['active'] = False
        self.write(vals)

    @api.model
    def _cron(self):
        opts = options(self.env)
        if not opts['scheduling']:
            return
        due = self.search([('next_execution','<=',fields.Datetime.now())],order='next_execution,id',limit=opts['cron_batch'])
        for job in due.try_lock_for_update():
            try:
                with self.env.cr.savepoint():
                    if job.end_date and datetime.now(ZoneInfo(job.timezone)).date()>job.end_date:
                        job.active = False
                        continue
                    if not job.user_id.active or job.company_id not in job.user_id.company_ids:
                        job._finish(False)
                        continue
                    scoped = job.with_user(job.user_id).with_context({},allowed_company_ids=[job.company_id.id],tz=job.timezone)
                    scoped.check_access('write')
                    ok,_ = scoped._send()
                    job._finish(ok)
            except Exception:
                job._finish(False)
