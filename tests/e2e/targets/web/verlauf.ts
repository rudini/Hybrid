import { target } from '../../screenplay/target';

// The history in the sidebar, the audit log dialog and the settings that switch history on and off
// (hybrid/ui.html: #history, #auditdlg, #settings)

export const historyNote = target('Hinweis zum Verlauf', (page) => page.locator('.history .sidenote'));
export const historyEntries = target('Gespräche im Verlauf', (page) => page.locator('#history .hopen'));
export const lockedHistoryEntries = target('Gespräche mit «Nur lokal» im Verlauf', (page) => page.locator('#history .hopen.priv'));
export const historyEntry = (title: string) => target(`Gespräch «${title}»`, (page) => page.locator('#history .hopen').filter({ hasText: title }));
export const deleteHistoryEntry = (title: string) =>
	target(`× von «${title}»`, (page) => page.locator('#history .hrow').filter({ hasText: title }).locator('.hdel'));
export const clearHistory = target('Verlauf leeren', (page) => page.locator('#clearhist'));

export const openAudit = target('Protokoll', (page) => page.locator('#openaudit'));
export const auditList = target('Einträge des Protokolls', (page) => page.locator('#auditlist'));
export const clearAudit = target('Protokoll leeren', (page) => page.locator('#clearaudit'));
export const answerPrivacyBody = target('Details des Datenschutz-Kastens', (page) => page.locator('#thread .turn').last().locator('.pbody'));

export const openSettings = target('Einstellungen', (page) => page.locator('#side [data-settings]'));
export const saveHistorySetting = target('Gespräche speichern', (page) => page.locator('#setform [name="save_history"]'));
export const saveSettings = target('Speichern', (page) => page.locator('#save'));
