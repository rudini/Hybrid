import type { Activity } from '../screenplay/actor';
import { throughSurface } from '../screenplay/abilities';
import { Check, Click, Dialogs } from '../screenplay/interactions';
import { Count, Visibility } from '../screenplay/questions';
import {
	clearAudit,
	clearHistory,
	deleteHistoryEntry,
	historyEntries,
	historyEntry,
	openAudit,
	openSettings,
	saveHistorySetting,
	saveSettings
} from '../targets/web/verlauf';
import { command, waitForTheAnswer } from './frage';

const historyShows = (title: string): Activity => async (actor) => {
	await actor.sees(Count.of(historyEntry(title)), { timeout: 15000 }).toBeGreaterThan(0);
};

export const openFromHistory = (title: string): Activity => async (actor) =>
	actor.attemptsTo(historyShows(title), Click.on(historyEntry(title)));

export const deleteFromHistory = (title: string, answer: 'accept' | 'dismiss'): Activity => async (actor) =>
	actor.attemptsTo(historyShows(title), Dialogs[answer], Click.on(deleteHistoryEntry(title)));

export const clearTheHistory: Activity = async (actor) => {
	await actor.attemptsTo(waitForTheAnswer);
	await actor.sees(Visibility.of(clearHistory), { timeout: 15000 }).toBe(true);
	await actor.attemptsTo(Dialogs.accept, Click.on(clearHistory));
};

/** Settings › Verlauf: «Gespräche speichern» off; Veilo then asks whether the saved ones go too */
export const switchHistoryOffAndDeleteIt: Activity = async (actor) => {
	await actor.attemptsTo(waitForTheAnswer);
	await actor.sees(Count.of(historyEntries), { timeout: 15000 }).toBeGreaterThan(0);
	await actor.attemptsTo(Click.on(openSettings), Check.off(saveHistorySetting), Dialogs.accept, Click.on(saveSettings));
};

export const openTheAuditLog = throughSurface<Activity>({
	web: async (actor) => actor.attemptsTo(waitForTheAnswer, Click.on(openAudit)),
	tui: command('/audit')
});

export const clearTheAuditLog: Activity = async (actor) => actor.attemptsTo(Dialogs.accept, Click.on(clearAudit));
