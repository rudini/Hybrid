import type { Activity } from '../screenplay/actor';
import { savingFinished } from '../questions/einstellungen';
import { Check, Click, Dialogs, Enter, Press, Select } from '../screenplay/interactions';
import { Attribute, Count, Visibility } from '../screenplay/questions';
import {
	addExtension,
	advanced,
	advancedSummary,
	apiKeyField,
	cancelButton,
	cloudField,
	cloudModelOption,
	cloudModelPick,
	confirmRemote,
	editorApply,
	editorName,
	editorText,
	type Extension,
	extensionButton,
	historyField,
	languageField,
	localUrlField,
	publicName,
	saveButton,
	settingsButton,
	settingsDialog,
	strictField,
	term,
	termAdd,
	termField,
	testButton
} from '../targets/web/einstellungen';

/** Opens the settings, unless they are open; the dialog shows once its fields are filled from the server */
export const openTheSettings: Activity = async (actor) => {
	if (await actor.answer(Visibility.of(settingsDialog))) return;
	await actor.attemptsTo(Click.on(settingsButton));
	await actor.sees(Visibility.of(settingsDialog)).toBe(true);
};
/** Saves and waits for the server's answer, as the Treuhänder waits for the dialog to close or to show an error */
export const save: Activity = async (actor) => {
	await actor.attemptsTo(Click.on(saveButton));
	await actor.sees(savingFinished, { timeout: 15000 }).toBe(true);
};
export const cancel: Activity = Click.on(cancelButton);

export const chooseLanguage = (label: string): Activity => async (actor) =>
	actor.attemptsTo(openTheSettings, Select.option(label === 'English' ? 'en' : 'de').from(languageField));

const CLOUDS: Record<string, string> = { Claude: 'claude', Codex: 'codex', OpenCode: 'opencode', Antigravity: 'antigravity' };
export const chooseCloud = (label: string): Activity => async (actor) =>
	actor.attemptsTo(openTheSettings, Select.option(CLOUDS[label] ?? label).from(cloudField));

/** The models of a cloud service come from its CLI: one is picked once the list has it */
export const chooseCloudModel = (model: string): Activity => async (actor) => {
	await actor.sees(Count.of(cloudModelOption(model)), { timeout: 15000 }).toBeGreaterThan(0);
	await actor.attemptsTo(Select.option(model).from(cloudModelPick));
};

/** A new address for the local model; the page takes it on «change», as when the person leaves the field */
export const enterServerAddress = (url: string): Activity => async (actor) =>
	actor.attemptsTo(openTheSettings, Enter.theValue(url).into(localUrlField), Press.keyIn('Tab', localUrlField));
export const testTheLocalModel: Activity = async (actor) => actor.attemptsTo(openTheSettings, Click.on(testButton));
export const trustTheDevice: Activity = Check.on(confirmRemote);
export const enterApiKey = (key: string): Activity => async (actor) => actor.attemptsTo(openTheSettings, Enter.theValue(key).into(apiKeyField));

export const addPrivateTerm = (name: string): Activity => async (actor) =>
	actor.attemptsTo(openTheSettings, Enter.theValue(name).into(termField), Click.on(termAdd));
export const removePrivateTerm = (name: string): Activity => async (actor) => actor.attemptsTo(openTheSettings, Click.on(term(name)));
export const takeBackRelease = (name: string): Activity => async (actor) => actor.attemptsTo(openTheSettings, Click.on(publicName(name)));

export const switchStrictModeOn: Activity = async (actor) => actor.attemptsTo(openTheSettings, Check.on(strictField));
export const switchHistoryOn: Activity = async (actor) => actor.attemptsTo(openTheSettings, Check.on(historyField));

const openAdvanced: Activity = async (actor) => {
	await actor.attemptsTo(openTheSettings);
	if ((await actor.answer(Attribute.named('open').of(advanced))) === null) await actor.attemptsTo(Click.on(advancedSummary));
};
/** «Server hinzufügen» or «Skill hinzufügen»: a name and the text (JSON or SKILL.md), then «Übernehmen» */
export const addExtensionNamed = (kind: Extension, name: string, text: string): Activity => async (actor) =>
	actor.attemptsTo(
		openAdvanced,
		Click.on(addExtension(kind)),
		Enter.theValue(name).into(editorName),
		Enter.theValue(text).into(editorText),
		Click.on(editorApply)
	);
export const testExtension = (name: string): Activity => async (actor) =>
	actor.attemptsTo(openAdvanced, Click.on(extensionButton('mcp', name, 'Testen')));
export const deleteExtension = (kind: Extension, name: string): Activity => async (actor) =>
	actor.attemptsTo(openAdvanced, Dialogs.accept, Click.on(extensionButton(kind, name, 'Löschen')));
