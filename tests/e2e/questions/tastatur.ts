import { question } from '../screenplay/actor';
import { Attribute } from '../screenplay/questions';
import { answerTab } from '../targets/web/frage';

const TABS: Record<string, 'answer' | 'sources' | 'steps'> = { Antwort: 'answer', Quellen: 'sources', Schritte: 'steps' };

/** Whether a tab of the last answer is the chosen one */
export const tabChosen = (name: string) =>
	question(`ob der Reiter ${name} gewählt ist`, async (actor) => (await Attribute.named('aria-selected').of(answerTab(TABS[name])).answeredBy(actor)) === 'true');
