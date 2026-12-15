import { createBdd } from 'playwright-bdd';
import { test } from '../fixtures/test';

// The world around Veilo: what the cloud service answers, what the Privacy Gate's model finds, the local model

const { Given } = createBdd(test);

Given('die Online-KI antwortet auf {string} mit {string}', async ({ veilo }, when: string, answer: string) => {
	veilo.cloudAnswers(when, [{ say: answer }]);
});
