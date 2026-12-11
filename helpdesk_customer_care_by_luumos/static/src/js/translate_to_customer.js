import { Composer } from "@mail/core/common/composer";
import { _t } from "@web/core/l10n/translation";
import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";
import { Component, markup, useState } from "@odoo/owl";

/**
 * Translate to customer: the agent's reply, in the customer's language, in the
 * reply box before it is sent. The agent reads the result and can undo it.
 */
async function translateToCustomer(notification, ticketId, content, isHtml) {
    const result = await rpc("/helpdesk_customer_care_by_luumos/translate_to_customer", {
        ticket_id: ticketId,
        content,
        is_html: isHtml,
    });
    if (result.error) {
        notification.add(result.error, { type: "danger" });
        return null;
    }
    if (!result.changed) {
        notification.add(_t("This is already in %s.", result.lang_name), { type: "info" });
        return null;
    }
    notification.add(_t("Translated to %s. Read it before you send it.", result.lang_name), {
        type: "success",
    });
    return result.content;
}

function useTranslateState() {
    return useState({ loading: false, original: null, translated: null });
}

// The reply box in the ticket's chatter.
patch(Composer.prototype, {
    setup() {
        super.setup(...arguments);
        this.luumosTranslate = useTranslateState();
        this.luumosNotification = useService("notification");
    },

    get luumosCanTranslate() {
        return Boolean(
            this.thread?.model === "helpdesk.ticket" &&
                this.props.type !== "note" &&
                !this.props.composer.message &&
                this.store.hasMessageTranslationFeature
        );
    },

    get luumosCanUndoTranslation() {
        const state = this.luumosTranslate;
        return state.translated !== null && this.props.composer.text === state.translated;
    },

    async onClickLuumosTranslate() {
        const composer = this.props.composer;
        const state = this.luumosTranslate;
        if (state.loading || !composer.text.trim()) {
            return;
        }
        state.loading = true;
        try {
            const original = composer.text;
            const content = await translateToCustomer(
                this.luumosNotification,
                this.thread.id,
                original,
                false
            );
            if (content !== null) {
                state.original = original;
                state.translated = content;
                composer.text = content;
            }
        } finally {
            state.loading = false;
        }
    },

    onClickLuumosUndoTranslation() {
        this.props.composer.text = this.luumosTranslate.original;
        this.luumosTranslate.translated = null;
    },
});

// The full composer: an HTML body.
export class LuumosTranslateToCustomer extends Component {
    static template = "helpdesk_customer_care_by_luumos.TranslateToCustomer";
    static props = { ...standardWidgetProps };

    setup() {
        this.state = useTranslateState();
        this.notification = useService("notification");
        this.store = useState(useService("mail.store"));
    }

    get record() {
        return this.props.record;
    }

    get ticketId() {
        try {
            return JSON.parse(this.record.data.res_ids || "[]")[0] || false;
        } catch {
            return false;
        }
    }

    get visible() {
        return (
            this.record.data.model === "helpdesk.ticket" &&
            Boolean(this.ticketId) &&
            this.store.hasMessageTranslationFeature
        );
    }

    get canUndo() {
        return (
            this.state.translated !== null &&
            String(this.record.data.body) === String(this.state.translated)
        );
    }

    async onClickTranslate() {
        const state = this.state;
        const body = String(this.record.data.body || "");
        if (state.loading || !body.trim()) {
            return;
        }
        state.loading = true;
        try {
            const content = await translateToCustomer(this.notification, this.ticketId, body, true);
            if (content !== null) {
                state.original = body;
                await this.record.update({ body: markup(content) });
                state.translated = String(this.record.data.body);
            }
        } finally {
            state.loading = false;
        }
    }

    async onClickUndo() {
        await this.record.update({ body: markup(this.state.original) });
        this.state.translated = null;
    }
}

registry.category("view_widgets").add("luumos_cc_translate_to_customer", {
    component: LuumosTranslateToCustomer,
});
