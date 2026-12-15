import type { Locator, Page } from '@playwright/test';

/** A named description of where something is on the page; interactions and web questions find it */
export type Target = { locate(page: Page): Locator; toString(): string };

export const target = (description: string, locate: (page: Page) => Locator): Target => ({
	locate,
	toString: () => description
});

/** A named place on the terminal screen: the lines it covers, found in the whole transcript */
export type ScreenTarget = { find(lines: string[]): string[]; toString(): string };

export const screenTarget = (description: string, find: (lines: string[]) => string[]): ScreenTarget => ({
	find,
	toString: () => description
});
