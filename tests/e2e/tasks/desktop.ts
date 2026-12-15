import { join } from 'node:path';
import type { Activity } from '../screenplay/actor';
import { throughSurface } from '../screenplay/abilities';
import { Click, Download } from '../screenplay/interactions';
import { MacApp } from '../screenplay/mac-app';
import { Attribute } from '../screenplay/questions';
import { TheCloud } from '../screenplay/stand-ins';
import { linkInTheAnswer, saveSentText, sentText, sentTextSummary } from '../targets/web/frage';
import { openThePrivacyDetails, waitForTheAnswer } from './frage';

export const chooseSettingsInTheMenu: Activity = MacApp.openSettingsFromMenu;
export const chooseSettingsInTheMenuWhileAnswering: Activity = async (actor) => {
	await actor.sees(TheCloud.calls).toBeGreaterThan(0);
	await actor.attemptsTo(MacApp.openSettingsFromMenu);
};
export const reloadFromTheMenuAfterTheAnswer: Activity = async (actor) => actor.attemptsTo(waitForTheAnswer, MacApp.reloadFromMenu);
export const dropFolderOnTheDock = (home: string, path: string): Activity => MacApp.dropFoldersOnDockIcon([join(home, path)]);

/** «Als Textdatei speichern» under «Was genau an die Cloud ging»: the app saves it, the browser downloads it */
export const saveTheSentText = (label: string): Activity =>
	throughSurface<Activity>({
		web: async (actor) => actor.attemptsTo(showTheSentText(label), Download.by(saveSentText(label))),
		desktop: async (actor) => actor.attemptsTo(showTheSentText(label), Click.on(saveSentText(label))),
		tui: async () => {
			throw new Error('Die TUI zeigt gesendete Texte mit /outbox');
		}
	});
const showTheSentText = (label: string): Activity => async (actor) => {
	await actor.attemptsTo(openThePrivacyDetails);
	if ((await actor.answer(Attribute.named('open').of(sentText(label)))) === null) await actor.attemptsTo(Click.on(sentTextSummary(label)));
};

export const openTheLinkInTheAnswer: Activity = async (actor) => actor.attemptsTo(waitForTheAnswer, Click.on(linkInTheAnswer));
export const quitTheApp: Activity = MacApp.quit;
export const crashTheApp: Activity = MacApp.forceQuit;
