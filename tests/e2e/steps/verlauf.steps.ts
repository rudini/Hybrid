import { createBdd } from 'playwright-bdd';
import { test } from '../fixtures/test';
import {
	auditLog,
	auditOfTheAnswer,
	conversationsInHistory,
	historyNoteText,
	historySize,
	lockedConversationsInHistory
} from '../questions/verlauf';
import { waitForTheAnswer } from '../tasks/frage';
import {
	clearTheAuditLog,
	clearTheHistory,
	deleteFromHistory,
	openFromHistory,
	openTheAuditLog,
	switchHistoryOffAndDeleteIt
} from '../tasks/verlauf';

const { Given, When, Then } = createBdd(test);
const LONG = { timeout: 15000 };

Given('der Verlauf ist eingeschaltet', async ({ veilo }) => {
	veilo.setting('save_history', true);
});

Given('Gespräche werden {int} Tage aufbewahrt', async ({ veilo }, days: number) => {
	veilo.setting('history_days', days);
});

Given('Veilo hat vor {int} Tagen das Gespräch {string} gespeichert', async ({ veilo }, days: number, title: string) => {
	veilo.savedConversation(title, days);
});

Given('auch Gespräche mit «Nur lokal» werden gespeichert', async ({ veilo }) => {
	veilo.setting('save_private_history', true);
});

When('der Treuhänder das Gespräch {string} aus dem Verlauf öffnet', async ({ treuhaender }, title: string) => {
	await treuhaender.attemptsTo(openFromHistory(title));
});

When('der Treuhänder das Gespräch {string} löscht und die Rückfrage bestätigt', async ({ treuhaender }, title: string) => {
	await treuhaender.attemptsTo(deleteFromHistory(title, 'accept'));
});

When('der Treuhänder das Gespräch {string} löscht und die Rückfrage verneint', async ({ treuhaender }, title: string) => {
	await treuhaender.attemptsTo(deleteFromHistory(title, 'dismiss'));
});

When('der Treuhänder den Verlauf leert und die Rückfrage bestätigt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(clearTheHistory);
});

When('der Treuhänder nach der Antwort den Verlauf in den Einstellungen ausschaltet und das Löschen bestätigt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(switchHistoryOffAndDeleteIt);
});

When('der Treuhänder das Protokoll öffnet', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(openTheAuditLog);
});

When('der Treuhänder nach der Antwort das Protokoll öffnet', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(openTheAuditLog);
});

When('der Treuhänder das Protokoll leert und die Rückfrage bestätigt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(clearTheAuditLog);
});

Then('sagt der Verlauf {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(historyNoteText).toBe(text);
});

Then('enthält der Verlauf keine Gespräche', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(waitForTheAnswer);
	await treuhaender.sees(historySize).toBe(0);
});

Then('enthält der Verlauf das Gespräch {string}', async ({ treuhaender }, title: string) => {
	await treuhaender.sees(conversationsInHistory, LONG).toContain(title);
});

Then('enthält der Verlauf das Gespräch {string} nicht', async ({ treuhaender }, title: string) => {
	await treuhaender.sees(historySize, LONG).toBeGreaterThan(0);
	await treuhaender.sees(conversationsInHistory).not.toContain(title);
});

Then('enthält der Verlauf das Gespräch {string} mit Schloss', async ({ treuhaender }, title: string) => {
	await treuhaender.sees(lockedConversationsInHistory, LONG).toContain(title);
});

Then('steht im Protokoll {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(auditLog, LONG).toContain(text);
});

Then('steht im Protokoll nirgends {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(auditLog).not.toContain(text);
});

Then('ist das Protokoll leer', async ({ treuhaender }) => {
	await treuhaender.sees(auditLog, LONG).toMatch(/Das Protokoll ist leer\.|Noch kein Audit-Log vorhanden\./);
});

Then('zeigt das Protokoll der Antwort {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(auditOfTheAnswer, LONG).toContain(text);
});
