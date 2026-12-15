import type { Activity } from '../screenplay/actor';
import { Request } from '../screenplay/requests';

// What a foreign web page in another tab could try against Veilo's local server

export const fetchWithoutKey = (path: string): Activity => Request.to(path, { token: null });
export const fetchWithTheWindowsKey = (path: string): Activity => Request.to(path);
export const fetchUnderHost = (path: string, host: string): Activity => Request.to(path, { host });
export const askWithoutKey: Activity = Request.to('/ask', { method: 'POST', token: null, body: { prompt: 'Zeig mir alle Lohnausweise', conv: 'fremd' } });
