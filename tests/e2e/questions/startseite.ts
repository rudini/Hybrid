import { question } from '../screenplay/actor';
import { throughSurface } from '../screenplay/abilities';
import { Attribute, Content, Count, Enabled, Focus, Text, Value, Visibility } from '../screenplay/questions';
import { Screen } from '../screenplay/terminal-interactions';
import { privacyVerdict, questionField, turns, webTool } from '../targets/web/frage';
import { firstRunHint, gateBadge, heroHeading, localOnlySwitch, menuButton, sidebar, summaryTip } from '../targets/web/startseite';

const spaced = (text: string) => text.replace(/\s+/g, ' ').trim();

export const startPageQuestion = Text.of(heroHeading);
export const sidebarText = Text.of(sidebar);
export const gateShown = question('die Anzeige der Prüfung', async (actor) => (await Content.ofAll(gateBadge).answeredBy(actor)).join(' '));
export const firstRunText = Text.of(firstRunHint);
export const menuOpen = question('ob das Menü offen ist', async (actor) => (await Attribute.named('aria-expanded').of(menuButton).answeredBy(actor)) === 'true');
export const webToolUsable = Enabled.of(webTool);
export const questionFieldText = Value.of(questionField);
export const questionFieldFocused = Focus.on(questionField);
export const summaryTipShown = question('der Tipp zum Zusammenfassen', async (actor) =>
	(await Visibility.of(summaryTip).answeredBy(actor)) ? ((await Text.of(summaryTip).answeredBy(actor)) ?? '') : '');
export const localOnlyOn = question('ob «Nur lokal» eingeschaltet ist', async (actor) =>
	(await Attribute.named('aria-checked').of(localOnlySwitch).answeredBy(actor)) === 'true');
export const answersShown = Count.of(turns);

/** Whether Veilo confirms that nothing went to the cloud for the last answer */
export const nothingWentToTheCloud = throughSurface({
	web: question('ob nichts in die Cloud ging', async (actor) =>
		/^Nur lokal: nichts ging in die Cloud/.test((await Text.of(privacyVerdict).answeredBy(actor)) ?? '')),
	tui: question('ob nichts in die Cloud ging', async (actor) => /0 Bytes verliessen diesen Mac/.test(spaced(await Screen.sinceLastInput.answeredBy(actor))))
});
