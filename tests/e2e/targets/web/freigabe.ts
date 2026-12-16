import { target } from '../../screenplay/target';

// The card of a text that waits for the Treuhänder's approval before it goes to the cloud (veilo/ui.html, review())

const openCard = (page: Parameters<Parameters<typeof target>[1]>[0]) => page.locator('#thread .turn .review:not(.decided)').last();
export const reviewText = target('Text in der Freigabe', (page) => openCard(page).locator('pre.sent'));
export const replaceSelection = target('«Markierung ersetzen» der Freigabe', (page) => openCard(page).locator('[data-mark]'));
export const approveButton = target('«Senden» der Freigabe', (page) => openCard(page).locator('[data-send]'));
