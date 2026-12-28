// Unsent chat text, kept in this tab only. A queued message is one the user already pressed Send on (from the home page).
const DRAFT = 'axenqo.chat.', QUEUE = 'axenqo.chatqueue';
export const readDraft = agent => sessionStorage.getItem(DRAFT + agent) || '';
export const saveDraft = (agent, text) => (text ? sessionStorage.setItem(DRAFT + agent, text) : sessionStorage.removeItem(DRAFT + agent));
export function queueMessage(agent, text) { saveDraft(agent, text); sessionStorage.setItem(QUEUE, agent); }
/** True once, for the persona the message was meant for. */
export function takeQueued(agent) { const hit = sessionStorage.getItem(QUEUE) === agent; sessionStorage.removeItem(QUEUE); return hit; }
