import { expect } from '@playwright/test';
import { createBdd } from 'playwright-bdd';
import { test } from '../fixtures/test';
import { settingsOpen } from '../questions/einstellungen';
import { MacAppState } from '../screenplay/mac-app';
import { Document, Downloads } from '../screenplay/questions';
import { throughSurface } from '../screenplay/abilities';
import { TheMac } from '../screenplay/stand-ins';
import { attached } from '../questions/ordner';
import {
	chooseSettingsInTheMenu,
	chooseSettingsInTheMenuWhileAnswering,
	crashTheApp,
	dropFolderOnTheDock,
	openTheLinkInTheAnswer,
	quitTheApp,
	reloadFromTheMenuAfterTheAnswer,
	saveTheSentText
} from '../tasks/desktop';

const { When, Then } = createBdd(test);
const LONG = { timeout: 15000 };
const savedTexts = throughSurface({ web: Downloads.texts, desktop: MacAppState.savedTexts, tui: Downloads.texts });

When('der Treuhänder im Menü «Einstellungen …» wählt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(chooseSettingsInTheMenu);
});

When('der Treuhänder während der Antwort im Menü «Einstellungen …» wählt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(chooseSettingsInTheMenuWhileAnswering);
});

When('der Treuhänder nach der Antwort im Menü «Neu laden» wählt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(reloadFromTheMenuAfterTheAnswer);
});

When('der Treuhänder den Ordner {string} auf das Dock-Symbol zieht', async ({ treuhaender, veilo }, path: string) => {
	await treuhaender.attemptsTo(dropFolderOnTheDock(veilo.home, path));
});

When('der Treuhänder den gesendeten Text {string} als Textdatei speichert', async ({ treuhaender }, label: string) => {
	await treuhaender.attemptsTo(saveTheSentText(label));
});

When('der Treuhänder den Link in der Antwort öffnet', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(openTheLinkInTheAnswer);
});

When('der Treuhänder die App beendet', async ({ treuhaender }) => {
	await treuhaender.sees(attached).toHaveLength(1);
	await treuhaender.sees(TheMac.filesIn('uploads-')).toHaveLength(1);
	await treuhaender.attemptsTo(quitTheApp);
});

When('die App abstürzt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(crashTheApp);
});

Then('läuft die Seite als Mac-App', async ({ treuhaender }) => {
	await treuhaender.sees(Document.hasClass('macapp')).toBe(true);
});

Then('sind die Einstellungen offen', async ({ treuhaender }) => {
	await treuhaender.sees(settingsOpen).toBe(true);
});

Then('piept die App', async ({ treuhaender }) => {
	await treuhaender.sees(MacAppState.menuBeeped).toBe(true);
});

Then('meldet die App keinen Fehler', async ({ treuhaender }) => {
	await treuhaender.sees(MacAppState.dockAlert).toBe('');
});

Then('meldet die App {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(MacAppState.dockAlert).toContain(text);
});

Then('hat die App {string} gespeichert', async ({ treuhaender }, filename: string) => {
	await treuhaender.sees(MacAppState.savedFiles, LONG).toContain(filename);
});

Then('hat der Browser {string} heruntergeladen', async ({ treuhaender }, filename: string) => {
	await treuhaender.sees(Downloads.names, LONG).toContain(filename);
});

Then('enthält die gespeicherte Datei {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(savedTexts).toContainEqual(expect.stringContaining(text));
});

Then('öffnet die App {string} im Standardbrowser', async ({ treuhaender }, url: string) => {
	await treuhaender.sees(MacAppState.openedInBrowser).toContain(url);
});

Then('läuft Veilo nicht mehr', async ({ treuhaender }) => {
	await treuhaender.sees(TheMac.veiloRunning, LONG).toBe(false);
});

Then('liegen keine Kopien von Anhängen mehr auf dem Mac', async ({ treuhaender }) => {
	await treuhaender.sees(TheMac.filesIn('uploads-')).toEqual([]);
});
