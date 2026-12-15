import { question } from '../screenplay/actor';
import { throughSurface } from '../screenplay/abilities';
import { Content, Count, Text } from '../screenplay/questions';
import { Screen } from '../screenplay/terminal-interactions';
import { answerPrivacyBody, auditList, historyEntries, historyNote, lockedHistoryEntries } from '../targets/web/verlauf';

const spaced = (text: string) => text.replace(/\s+/g, ' ').trim();

export const historyNoteText = Text.of(historyNote);
export const conversationsInHistory = Text.ofAll(historyEntries);
export const lockedConversationsInHistory = Text.ofAll(lockedHistoryEntries);
export const historySize = Count.of(historyEntries);

/** The audit log as it is shown: the dialog on the web, the `/audit` table in the TUI */
export const auditLog = throughSurface({
	web: question('das Protokoll', async (actor) => (await Text.of(auditList).answeredBy(actor)) ?? ''),
	tui: question('das Protokoll', async (actor) => spaced(await Screen.sinceLastInput.answeredBy(actor)))
});

export const auditOfTheAnswer = question('das Protokoll der Antwort', async (actor) =>
	spaced((await Content.ofAll(answerPrivacyBody).answeredBy(actor)).join(' ')));
