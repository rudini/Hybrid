import { target } from '../../screenplay/target';

// The question field, the send/stop button and the answers of the conversation (hybrid/ui.html: #form, #thread)

export const questionField = target('Fragefeld', (page) => page.locator('#q'));
export const sendButton = target('Senden/Stoppen', (page) => page.locator('#send'));
export const turns = target('Antworten des Gesprächs', (page) => page.locator('#thread .turn'));
const lastTurn = (page: Parameters<Parameters<typeof target>[1]>[0]) => page.locator('#thread .turn').last();
export const lastAnswer = target('letzte Antwort', (page) => lastTurn(page).locator('.answer'));
export const lastAnswerBusy = target('letzte Antwort (in Arbeit)', (page) => lastTurn(page).locator('.answer[aria-busy="true"]'));
export const lastAnswerMarks = target('hervorgehobene Werte der letzten Antwort', (page) => lastTurn(page).locator('.answer mark.pv'));
export const lastQuestionHeading = target('Frage über der letzten Antwort', (page) => lastTurn(page).locator('h2'));
