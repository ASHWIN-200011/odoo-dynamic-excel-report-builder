import { Component, proxy, useProps, onWillStart } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

const REPORT = "dynamic.excel.report";
const SHEET = REPORT + ".sheet";
const fields = registry.category("fields");

export class SourcePicker extends Component {
    static template = "der.Source";
    props = useProps({ ...standardFieldProps });
    setup() {
        const orm = useService("orm");
        onWillStart(async () => {
            this.sources = await orm.call(SHEET, "sources", []);
        });
    }
    change(ev) {
        const model = ev.target.value;
        if (!model || this.sources.some(([key]) => key === model)) {
            return this.props.record.update({ model_name: model });
        }
        ev.target.value = this.props.record.data.model_name || "";
    }
}
fields.add("der_source", { component: SourcePicker, supportedTypes: ["char"] });

export class ColumnPicker extends Component {
    static template = "der.Columns";
    props = useProps({ ...standardFieldProps });
    setup() {
        this.orm = useService("orm");
        this.state = proxy({ items: [], search: "", selected: [], open: false, busy: false });
    }
    async toggle() {
        const state = this.state;
        state.open = !state.open;
        if (state.open) {
            state.selected = [];
            this.model = this.props.record.data.model_name;
            state.items = await this.orm.call(SHEET, "available_fields", [this.model]);
        }
    }
    get matches() {
        const q = this.state.search.toLowerCase();
        return this.state.items.filter((item) => item.join(" ").toLowerCase().includes(q));
    }
    select(key) {
        const selected = this.state.selected;
        this.state.selected = selected.includes(key) ? selected.filter((x) => x !== key) : [...selected, key];
    }
    async add() {
        const data = this.props.record.data;
        if (this.state.busy || this.model !== data.model_name) {
            return;
        }
        this.state.busy = true;
        try {
            for (const key of this.state.selected) {
                const label = this.state.items.find((item) => item[0] === key)[1];
                await data.line_ids.addNewRecord({
                    position: "bottom", mode: "readonly",
                    context: { default_field_path: key, default_name: label },
                });
            }
            this.state.open = false;
        } finally {
            this.state.busy = false;
        }
    }
}
fields.add("der_bulk", { component: ColumnPicker, supportedTypes: ["char"] });

class Workspace extends Component {
    props = useProps({ ...standardActionServiceProps });
    setup() {
        this.action = useService("action");
        this.orm = useService("orm");
        this.state = proxy({ busy: false, error: "", data: null, index: 0, limit: 0 });
        this.params = this.props.action.params || {};
        this.refresh();
    }
    async refresh() {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        try {
            this.state.data = await this.fetch();
        } catch (error) {
            this.state.error = error.data?.message || _t("Unable to load reports. Check your access and filters.");
        } finally {
            this.state.busy = false;
        }
    }
    open(model, id = false) {
        return this.action.doAction({
            type: "ir.actions.act_window", res_model: REPORT + model,
            views: [[false, "form"]], res_id: id,
        });
    }
    menu(key) {
        return this.action.doAction("dynamic_excel_report_builder.action_" + key);
    }
}

export class Dashboard extends Workspace {
    static template = "der.Dashboard";
    cards = [
        [_t("All reports"), "all", "description"], [_t("My reports"), "mine", "person"],
        [_t("Generated today"), "history", "today"], [_t("Active schedules"), "schedules", "schedule"],
        [_t("Failed reports"), "history", "error"], [_t("Favourites"), "favorites", "star"],
    ];
    sections = [
        [_t("Recent runs"), "recent", ".history"], [_t("Frequently used"), "popular", ""],
        [_t("Favourites"), "favorites", ""], [_t("Upcoming deliveries"), "due", ".schedule"],
        [_t("Recent failures"), "failed", ".history"],
    ];
    fetch() {
        return this.orm.call(REPORT, "dashboard", []);
    }
    get trend() {
        const days = {};
        for (const [day, status, count] of this.state.data.trend) {
            days[day] ||= { day, success: 0, failed: 0 };
            days[day][status] = count;
        }
        const series = Object.values(days).sort((a,b) => a.day.localeCompare(b.day));
        const max = Math.max(1, ...series.map((d) => d.success + d.failed));
        return series.map((d) => ({ ...d, scale: 100 / max }));
    }
}

export class ReportPreview extends Workspace {
    static template = "der.Preview";
    fetch() {
        return this.orm.call(REPORT, "preview_data", [[this.params.id], this.state.limit, this.params.wizard || false]);
    }
    resize(ev) {
        this.state.limit = Number(ev.target.value);
        return this.refresh();
    }
    async download() {
        const action = await this.orm.call(REPORT, "action_download", [[this.params.id], this.params.wizard || false]);
        return this.action.doAction(action);
    }
}
registry.category("actions").add("der.dashboard", Dashboard);
registry.category("actions").add("der.preview", ReportPreview);
