import { messageActionsRegistry } from "@mail/core/common/message_actions";

/**
 * On helpdesk tickets, Translate takes the first message action slot and the
 * emoji reaction and star go: agents translate customer mail, they do not
 * react to it. Every other thread keeps the standard actions.
 */
const onTicket = (component) => component.props.thread?.model === "helpdesk.ticket";

for (const id of ["reaction", "toggle-star"]) {
    const action = messageActionsRegistry.get(id, null);
    if (action) {
        const condition = action.condition;
        action.condition = (component) => !onTicket(component) && condition(component);
    }
}

const translate = messageActionsRegistry.get("toggle-translation", null);
if (translate) {
    const sequence = translate.sequence;
    translate.sequence = (component) =>
        onTicket(component) ? 1 : typeof sequence === "function" ? sequence(component) : sequence;
}
