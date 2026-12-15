import { target } from '../../screenplay/target';

// The question field, the send/stop button and the answers of the conversation (hybrid/ui.html: #form, #thread)

export const questionField = target('Fragefeld', (page) => page.locator('#q'));
export const sendButton = target('Senden/Stoppen', (page) => page.locator('#send'));
export const turns = target('Antworten des Gesprächs', (page) => page.locator('#thread .turn'));
const lastTurn = (page: Parameters<Parameters<typeof target>[1]>[0]) => page.locator('#thread .turn').last();
export const lastAnswer = target('letzte Antwort', (page) => lastTurn(page).locator('.answer'));
export const lastAnswerBusy = target('letzte Antwort (in Arbeit)', (page) => lastTurn(page).locator('.answer[aria-busy="true"]'));
export const lastAnswerMarks = target('hervorgehobene Werte der letzten Antwort', (page) => lastTurn(page).locator('.answer mark.pv'));
export const lastQuestionHeading = target('Frage über der letzten Antwort', (page) => lastTurn(page).locator('h2'));
export const lastTurn_ = target('letzte Antwort (ganz)', (page) => lastTurn(page));
export const lastAlerts = target('Meldungen der letzten Antwort', (page) => lastTurn(page).locator('.alerts'));
export const lastRetry = target('«Nochmals fragen» der Meldung', (page) => lastTurn(page).locator('.alerts button.retry').first());
export const lastCopy = target('Kopieren', (page) => lastTurn(page).locator('.actions .copy'));
export const stepsTab = target('Reiter Schritte', (page) => lastTurn(page).locator('[data-tab="steps"]'));
export const stepList = target('Schritte', (page) => lastTurn(page).locator('.steplist'));
export const sourcesTab = target('Reiter Quellen', (page) => lastTurn(page).locator('[data-tab="sources"]'));
export const sourceList = target('Quellen', (page) => lastTurn(page).locator('.sources'));
export const privacyBox = target('Datenschutz-Kasten', (page) => lastTurn(page).locator('details.privacy'));
export const privacySummary = target('Kopf des Datenschutz-Kastens', (page) => lastTurn(page).locator('details.privacy > summary'));
export const privacyVerdict = target('Urteil des Datenschutz-Kastens', (page) => lastTurn(page).locator('.privacy .verdict'));
export const privacyRows = target('erkannte private Werte', (page) => lastTurn(page).locator('.pbody table tbody tr'));
export const sentTexts = target('was an die Cloud ging', (page) => lastTurn(page).locator('.pbody pre.sent'));
export const releaseButton = (value: string) =>
	target(`«Nicht ersetzen» für ${value}`, (page) => lastTurn(page).locator(`[data-release="${value}"]`));
export const webTool = target('Werkzeug «Im Web suchen»', (page) => page.locator('#webtool'));
export const summaryTool = target('Werkzeug «Zusammenfassen»', (page) => page.locator('#sumtool'));
/** The files of the privacy box by what happened to them (hybrid/ui.html, privacy(): badge local, cloud, raw) */
export const filesKept = target('Dateien, die den Mac nicht verliessen', (page) => lastTurn(page).locator('.pbody li:has(.badge.local)'));
export const filesChecked = target('Dateien, die geprüft an die Cloud gingen', (page) => lastTurn(page).locator('.pbody li:has(.badge.cloud)'));
/** «Bei … anmelden» in the alert of an answer that failed for an expired sign-in */
export const signInFromTheAnswer = target('Anmelden in der Meldung', (page) => lastTurn(page).locator('.alerts [data-login]'));
/** One text in «Was genau an die Cloud ging», by its label («Ihre Frage», a file name …) */
export const sentText = (label: string) =>
	target(`gesendeter Text «${label}»`, (page) => lastTurn(page).locator('.pbody .outbox details').filter({ hasText: label }).first());
export const sentTextSummary = (label: string) =>
	target(`Kopf von «${label}»`, (page) => lastTurn(page).locator('.pbody .outbox details').filter({ hasText: label }).first().locator('summary'));
export const saveSentText = (label: string) =>
	target(`«Als Textdatei speichern» für «${label}»`, (page) => lastTurn(page).locator('.pbody .outbox details').filter({ hasText: label }).first().locator('[data-save]'));
export const linkInTheAnswer = target('Link in der Antwort', (page) => lastTurn(page).locator('.answer a[href]').first());
export const answerTab = (name: 'answer' | 'sources' | 'steps') => target(`Reiter ${name}`, (page) => lastTurn(page).locator(`[data-tab="${name}"]`));
