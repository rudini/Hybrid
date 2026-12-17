import { createBdd } from 'playwright-bdd';
import { test } from '../fixtures/test';

// The world around Veilo: the Treuhänder's folders, what the cloud service does, what the Privacy Gate's model finds,
// the local model. All of it is in place before Veilo starts (it starts at the Treuhänder's first action).

const { Given } = createBdd(test);

Given('im Ordner {string} liegt {string} mit {string}', async ({ veilo }, folder: string, file: string, content: string) => {
	veilo.folder(`Documents/${folder}`, { [file]: content });
});

// PDF, Word, Excel, pictures and ZIP archives are made in their real format (tests/e2e/stack/make_document.py)
Given('im Ordner {string} liegt der Scan {string}', async ({ veilo }, folder: string, file: string) => {
	veilo.folder(`Documents/${folder}`, { [file]: '' });
});

Given('im Ordner {string} liegt das Foto {string}', async ({ veilo }, folder: string, file: string) => {
	veilo.folder(`Documents/${folder}`, { [file]: '' });
});

Given('im Ordner {string} liegt {string} in einem unbekannten Format', async ({ veilo }, folder: string, file: string) => {
	veilo.folder(`Documents/${folder}`, { [file]: Buffer.from([0xca, 0xfe, 0xba, 0xbe, 0x00, 0xff, 0xfe, 0x81]) });
});

Given('der Ordner {string} ist verbunden', async ({ veilo }, folder: string) => {
	veilo.folder(`Documents/${folder}`);
	veilo.connectAtStart(`Documents/${folder}`);
});

Given('die Prüfung erkennt {string} als Person', async ({ veilo }, value: string) => {
	veilo.gateFinds('persons', value);
});

Given('die Prüfung erkennt {string} als Adresse', async ({ veilo }, value: string) => {
	veilo.gateFinds('addresses', value);
});

Given('die Online-KI antwortet auf {string} mit {string}', async ({ veilo }, when: string, answer: string) => {
	veilo.cloudAnswers(when, [{ say: answer }]);
});

Given('die Online-KI liest bei {string} die Datei {string}', async ({ veilo }, when: string, file: string) => {
	veilo.cloudAnswers(when, [{ tool: 'read_file', args: { path: veilo.pathOf(file) } }]);
});

Given('die Online-KI liest bei {string} die Datei {string} und antwortet {string}', async ({ veilo }, when: string, file: string, answer: string) => {
	veilo.cloudAnswers(when, [{ tool: 'read_file', args: { path: veilo.pathOf(file) } }, { say: answer }]);
});

Given(
	'die Online-KI lässt bei {string} das lokale Modell {string} zusammenfassen und antwortet {string}',
	async ({ veilo }, when: string, file: string, answer: string) => {
		veilo.cloudAnswers(when, [{ tool: 'ask_local', args: { task: 'Fasse zusammen', paths: [veilo.pathOf(file)] } }, { say: answer }]);
	}
);

Given('die Online-KI sucht bei {string} im Web nach {string} und findet {string}', async ({ veilo }, when: string, query: string, url: string) => {
	veilo.cloudAnswers(when, [{ web_search: query, urls: [url] }, { say: `Laut [Quelle](${url}) gilt das.` }]);
});

Given('die Online-KI ruft bei {string} die Webseite {string} ab', async ({ veilo }, when: string, url: string) => {
	veilo.cloudAnswers(when, [{ web_fetch: url }, { say: 'Fertig.' }]);
});

Given('die Online-KI braucht für {string} sehr lange', async ({ veilo }, when: string) => {
	veilo.cloudAnswers(when, [{ sleep: 60 }, { say: 'Endlich fertig.' }]);
});

Given('die Online-KI bricht bei {string} mit dem Fehler {string} ab', async ({ veilo }, when: string, message: string) => {
	veilo.cloudAnswers(when, [{ fail: message }]);
});

Given('das lokale Modell kann keine Werkzeuge aufrufen', async ({ veilo }) => {
	veilo.localModel({ no_tools: true });
});

Given('das lokale Modell ist nicht erreichbar', async ({ veilo }) => {
	veilo.setting('local_url', 'unreachable');
});

Given('der strikte Modus ist eingeschaltet', async ({ veilo }) => {
	veilo.setting('strict_privacy', true);
});

Given('die Freigabe vor dem Senden ist eingeschaltet', async ({ veilo }) => {
	veilo.setting('review_outgoing', true);
});

Given('{string} steht auf der Sperrliste', async ({ veilo }, pattern: string) => {
	veilo.setting('always_local', [...((veilo.settingOf('always_local') as string[]) ?? []), pattern]);
});

Given('{string} steht auf der Ausnahmeliste', async ({ veilo }, pattern: string) => {
	veilo.setting('upload_anyway', [...((veilo.settingOf('upload_anyway') as string[]) ?? []), pattern]);
});
