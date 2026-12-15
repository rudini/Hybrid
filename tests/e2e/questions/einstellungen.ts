import { question } from '../screenplay/actor';
import { Attribute, Enabled, Text, Value, Visibility } from '../screenplay/questions';
import {
	apiKeyField,
	editorMessage,
	type Extension,
	extensionMessage,
	extensionRows,
	publicNames,
	saveMessage,
	settingsButton,
	settingsDialog,
	termMessage,
	terms,
	testMessage
} from '../targets/web/einstellungen';

const chips = (texts: string[]) => texts.map((t) => t.replace(/\s*×$/, ''));

export const settingsOpen = Visibility.of(settingsDialog);
/** Saving is over: the dialog closed, or it stays open with an error */
export const savingFinished = question('whether saving the settings is over', async (actor) =>
	!(await actor.answer(settingsOpen)) || /\bbad\b/.test((await actor.answer(Attribute.named('class').of(saveMessage))) ?? ''));
export const settingsCanBeOpened = Enabled.of(settingsButton);
export const settingsMessage = Text.of(saveMessage);
export const connectionTestResult = Text.of(testMessage);
export const apiKeyValue = Value.of(apiKeyField);
export const apiKeyHint = Attribute.named('placeholder').of(apiKeyField);
export const privateTerms = question('die privaten Begriffe', async (actor) => chips(await Text.ofAll(terms).answeredBy(actor)));
export const privateTermsMessage = Text.of(termMessage);
export const releasedNames = question('die freigegebenen Namen', async (actor) => chips(await Text.ofAll(publicNames).answeredBy(actor)));
export const extensions = (kind: Extension) => Text.ofAll(extensionRows(kind));
export const extensionResult = (name: string) => Text.of(extensionMessage('mcp', name));
export const editorResult = Text.of(editorMessage);
