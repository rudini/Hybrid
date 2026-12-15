import { target } from '../../screenplay/target';

// The settings dialog (hybrid/ui.html: #settings, #setform); its fields by their form names

const form = (page: Parameters<Parameters<typeof target>[1]>[0]) => page.locator('#setform');
const field = (name: string, description: string) => target(description, (page) => form(page).locator(`[name="${name}"]`));

export const settingsButton = target('Einstellungen', (page) => page.locator('#side [data-settings]'));
export const settingsDialog = target('Einstellungen (Dialog)', (page) => page.locator('#settings'));
export const languageField = field('language', 'Sprache');
export const cloudField = field('cloud', 'Online-KI');
export const cloudModelPick = target('Modell der Online-KI', (page) => page.locator('#cloudpick'));
export const localUrlField = field('local_url', 'Server-Adresse');
export const apiKeyField = field('local_api_key', 'API-Key');
export const confirmRemote = field('confirm_remote', 'Ich vertraue diesem Gerät');
export const strictField = field('strict_privacy', 'Strikter Modus');
export const historyField = field('save_history', 'Gespräche speichern');
export const testButton = target('Verbindung testen', (page) => page.locator('#test'));
export const testMessage = target('Ergebnis des Verbindungstests', (page) => page.locator('#testmsg'));
export const saveMessage = target('Meldung beim Speichern', (page) => page.locator('#savemsg'));
export const saveButton = target('Speichern', (page) => page.locator('#save'));
export const cancelButton = target('Abbrechen', (page) => page.locator('#cancel'));

export const termField = target('neuer privater Begriff', (page) => page.locator('#termnew'));
export const termAdd = target('Begriff hinzufügen', (page) => page.locator('#termadd'));
export const termMessage = target('Meldung zu den privaten Begriffen', (page) => page.locator('#termmsg'));
export const terms = target('private Begriffe', (page) => page.locator('#termlist .filechip'));
export const term = (name: string) => target(`privater Begriff «${name}»`, (page) => page.locator('#termlist .filechip').filter({ hasText: name }));
export const publicNames = target('freigegebene Namen', (page) => page.locator('#publiclist .filechip'));
export const publicName = (name: string) =>
	target(`freigegebener Name «${name}»`, (page) => page.locator('#publiclist .filechip').filter({ hasText: name }));

export const advanced = target('Erweitert', (page) => page.locator('#setform details.adv'));
export const advancedSummary = target('«Erweitert» aufklappen', (page) => page.locator('#setform details.adv > summary'));
const list = { mcp: '#mcplist', skill: '#skilllist' } as const;
export type Extension = keyof typeof list;
export const addExtension = (kind: Extension) =>
	target(kind === 'mcp' ? 'Server hinzufügen' : 'Skill hinzufügen', (page) => page.locator(`${list[kind]} > button`));
export const editorName = target('Name im Editor', (page) => page.locator('.exted input'));
export const editorText = target('Inhalt im Editor', (page) => page.locator('.exted textarea'));
export const editorApply = target('Übernehmen', (page) => page.locator('.exted .btn.primary'));
export const editorMessage = target('Meldung im Editor', (page) => page.locator('.exted .msg'));
export const extensionRows = (kind: Extension) => target(kind === 'mcp' ? 'MCP-Server' : 'Skills', (page) => page.locator(`${list[kind]} .ext`));
const rowOf = (page: Parameters<Parameters<typeof target>[1]>[0], kind: Extension, name: string) =>
	page.locator(`${list[kind]} > div`).filter({ has: page.locator('.ext > b', { hasText: new RegExp(`^${name}$`) }) });
export const extensionButton = (kind: Extension, name: string, label: 'Testen' | 'Löschen') =>
	target(`${label} von «${name}»`, (page) => rowOf(page, kind, name).locator('.ext button', { hasText: label }));
export const extensionMessage = (kind: Extension, name: string) =>
	target(`Meldung zu «${name}»`, (page) => rowOf(page, kind, name).locator('p.msg'));
export const cloudModelOption = (value: string) => target(`Modell ${value} zur Wahl`, (page) => page.locator(`#cloudpick option[value="${value}"]`));

export const signInButton = target('Neu anmelden', (page) => page.locator('#cloudlogin'));
export const signInCancel = target('Anmeldung abbrechen', (page) => page.locator('#cloudcancel'));
export const signInMessage = target('Meldung zur Anmeldung', (page) => page.locator('#cloudauthmsg'));
export const signInLink = target('Link zur Anmeldeseite', (page) => page.locator('#cloudauthmsg a.authlink'));
