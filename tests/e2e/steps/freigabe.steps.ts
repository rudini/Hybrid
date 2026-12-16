import { createBdd } from 'playwright-bdd';
import { test } from '../fixtures/test';
import { refusesToReplaceAgain } from '../questions/freigabe';
import { approveTheText, markInTheReview, replaceInTheReview } from '../tasks/freigabe';

const { When, Then } = createBdd(test);

When('der Treuhänder in der Freigabe {string} zusätzlich ersetzen lässt', async ({ treuhaender }, term: string) => {
	await treuhaender.attemptsTo(replaceInTheReview(term));
});

When('der Treuhänder in der Freigabe {string} markiert', async ({ treuhaender }, term: string) => {
	await treuhaender.attemptsTo(markInTheReview(term));
});

When('der Treuhänder den Text freigibt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(approveTheText);
});

Then('lässt Veilo die Markierung nicht nochmals ersetzen', async ({ treuhaender }) => {
	await treuhaender.sees(refusesToReplaceAgain).toBe(true);
});
