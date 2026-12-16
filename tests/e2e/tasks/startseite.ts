import type { Activity } from '../screenplay/actor';
import { throughSurface } from '../screenplay/abilities';
import { Click, Open, Press, Window } from '../screenplay/interactions';
import { Terminal } from '../screenplay/terminal-interactions';
import { heroHeading, localOnlySwitch, menuButton, newConversation, summaryTipGo } from '../targets/web/startseite';
import { command, waitForTheAnswer } from './frage';

/** Opens Veilo: the page in the browser, the TUI in the terminal */
export const openVeilo = throughSurface<Activity>({ web: Open.veilo, tui: Terminal.start });

export const switchToLocalOnly = throughSurface<Activity>({ web: Click.on(localOnlySwitch), tui: command('/local') });
export const switchBackToTheCloud = throughSurface<Activity>({ web: Click.on(localOnlySwitch), tui: command('/hybrid') });
export const followTheSummaryTip: Activity = Click.on(summaryTipGo);

export const startANewConversation = throughSurface<Activity>({
	web: async (actor) => actor.attemptsTo(waitForTheAnswer, Click.on(newConversation)),
	tui: command('/new')
});

const SHORTCUT: Record<string, string> = { 'Ctrl+K': 'Control+k', '⌘K': 'Meta+k' };
export const pressAfterTheAnswer = (shortcut: string): Activity => async (actor) =>
	actor.attemptsTo(waitForTheAnswer, Press.key(SHORTCUT[shortcut] ?? shortcut));

export const narrowTheWindow = (width: number): Activity => Window.width(width);
export const openTheMenu: Activity = Click.on(menuButton);
export const pressEsc: Activity = Press.key('Escape');

/** «/» typed somewhere on the page, not in a field */
export const pressSlashOutsideTheField: Activity = async (actor) => actor.attemptsTo(Click.on(heroHeading), Press.key('/'));
