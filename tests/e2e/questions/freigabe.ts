import { question } from '../screenplay/actor';
import { throughSurface } from '../screenplay/abilities';
import { Enabled, Text } from '../screenplay/questions';
import { Screen } from '../screenplay/terminal-interactions';
import { replaceSelection } from '../targets/web/freigabe';
import { refusedAgain } from '../targets/tui/freigabe';

/** Whether Veilo refuses to replace the marked passage again: it touches a placeholder that is blacked out already */
export const refusesToReplaceAgain = throughSurface({
	web: question('ob Veilo die Markierung nicht nochmals ersetzt', async (actor) =>
		(await Enabled.of(replaceSelection).answeredBy(actor)) === false &&
		(await Text.of(replaceSelection).answeredBy(actor)) === 'Schon ersetzt'),
	tui: question('ob Veilo die Markierung nicht nochmals ersetzt', async (actor) =>
		(await Screen.of(refusedAgain).answeredBy(actor)).length > 0)
});
