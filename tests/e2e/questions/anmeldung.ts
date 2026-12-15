import { Attribute, Text } from '../screenplay/questions';
import { signInLink, signInMessage } from '../targets/web/einstellungen';

export const signInStatus = Text.of(signInMessage);
export const signInPage = Attribute.named('href').of(signInLink);
