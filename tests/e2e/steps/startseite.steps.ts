import { createBdd } from 'playwright-bdd';
import { test } from '../fixtures/test';
import {
	answersShown,
	firstRunText,
	gateShown,
	localOnlyOn,
	menuOpen,
	nothingWentToTheCloud,
	questionFieldFocused,
	questionFieldText,
	sidebarText,
	startPageQuestion,
	summaryTipShown,
	webToolUsable
} from '../questions/startseite';
import { tuiScreen, tuiToolbar } from '../questions/tui';
import { pressShiftTab, startTheTui } from '../tasks/tui';
import { Document } from '../screenplay/questions';
import { TheCloud } from '../screenplay/stand-ins';
import {
	followTheSummaryTip,
	narrowTheWindow,
	openTheMenu,
	openVeilo,
	pressAfterTheAnswer,
	pressEsc,
	pressSlashOutsideTheField,
	startANewConversation,
	switchBackToTheCloud,
	switchToLocalOnly
} from '../tasks/startseite';

const { Given, When, Then } = createBdd(test);

Given('Veilo ist auf Englisch gestellt', async ({ veilo }) => {
	veilo.setting('language', 'en');
});

Given('das Fenster ist {int} Pixel breit', async ({ treuhaender }, width: number) => {
	await treuhaender.attemptsTo(narrowTheWindow(width));
});

When('der Treuhänder Veilo öffnet', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(openVeilo);
});

When('der Treuhänder die TUI startet', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(startTheTui);
});

When('der Treuhänder auf «Nur lokal» umschaltet', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(switchToLocalOnly);
});

When('der Treuhänder wieder auf «Cloud mit Schutz» umschaltet', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(switchBackToTheCloud);
});

When('der Treuhänder Shift+Tab drückt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(pressShiftTab);
});

When('der Treuhänder dem Rat folgt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(followTheSummaryTip);
});

When('der Treuhänder nach der Antwort ein neues Gespräch beginnt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(startANewConversation);
});

When('der Treuhänder nach der Antwort {string} drückt', async ({ treuhaender }, shortcut: string) => {
	await treuhaender.attemptsTo(pressAfterTheAnswer(shortcut));
});

When('der Treuhänder das Menü öffnet', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(openTheMenu);
});

When('der Treuhänder Esc drückt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(pressEsc);
});

When('der Treuhänder ausserhalb des Fragefelds {string} drückt', async ({ treuhaender }, key: string) => {
	if (key !== '/') throw new Error(`nur «/» ist vorgesehen, nicht «${key}»`);
	await treuhaender.attemptsTo(pressSlashOutsideTheField);
});

Then('sagt Veilo, dass nichts in die Cloud ging', async ({ treuhaender }) => {
	await treuhaender.sees(nothingWentToTheCloud, { timeout: 30000 }).toBe(true);
});

Then('zeigt die Fusszeile der TUI {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(tuiToolbar).toContain(text);
});

Then('zeigt die TUI beim Start {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(tuiScreen, { timeout: 30000 }).toContain(text);
});

Then('lässt sich das Werkzeug «Im Web suchen» nicht wählen', async ({ treuhaender }) => {
	await treuhaender.sees(webToolUsable).toBe(false);
});

Then('zeigt die Seitenleiste {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(sidebarText, { timeout: 15000 }).toContain(text);
});

Then('zeigt Veilo {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(gateShown).toContain(text);
});

Then('enthält das Fragefeld {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(questionFieldText).toContain(text);
});

Then('rät Veilo, für eine Zusammenfassung auf «Nur lokal» umzuschalten', async ({ treuhaender }) => {
	await treuhaender.sees(summaryTipShown).toContain('Nur lokal');
});

Then('ist «Nur lokal» eingeschaltet', async ({ treuhaender }) => {
	await treuhaender.sees(localOnlyOn).toBe(true);
});

Then('setzt die Online-KI das Gespräch nicht fort', async ({ treuhaender }) => {
	await treuhaender.sees(TheCloud.calls, { timeout: 30000 }).toBe(2);
	await treuhaender.sees(TheCloud.resumed).toBe(false);
});

Then('zeigt Veilo keine Antworten mehr', async ({ treuhaender }) => {
	await treuhaender.sees(answersShown).toBe(0);
});

Then('fragt die Startseite {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(startPageQuestion).toBe(text);
});

Then('hat die Online-KI die Webseite {string} geöffnet', async ({ treuhaender }, url: string) => {
	await treuhaender.sees(TheCloud.fetched, { timeout: 30000 }).toContain(url);
});

Then('zeigt die Startseite den Hinweis {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(firstRunText).toContain(text);
});

Then('ist das Menü offen', async ({ treuhaender }) => {
	await treuhaender.sees(menuOpen).toBe(true);
});

Then('ist das Menü zu', async ({ treuhaender }) => {
	await treuhaender.sees(menuOpen).toBe(false);
});

Then('scrollt die Seite nicht seitwärts', async ({ treuhaender }) => {
	await treuhaender.sees(Document.scrollsSideways).toBe(false);
});

Then('steht der Cursor im Fragefeld', async ({ treuhaender }) => {
	await treuhaender.sees(questionFieldFocused).toBe(true);
});

Then('ist die Sprache der Seite {string}', async ({ treuhaender }, lang: string) => {
	await treuhaender.sees(Document.language).toBe(lang);
});

When('der Treuhänder ein neues Gespräch beginnt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(startANewConversation);
});
