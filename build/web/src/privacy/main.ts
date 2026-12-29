/**
 * Privacy page client script: theme application only. Downgraded to a blocking
 * <script> ahead of the stylesheet like the error page's -- see
 * src/error/main.ts.
 */
import { applyTheme } from '../shared/apply-theme';
import { matchThemeColorToHeader } from '../shared/theme-color';

applyTheme();

matchThemeColorToHeader();
