// Sets the stored theme on <html> before the first paint. Loaded as a blocking script in
// index.html, because the prerendered page paints before the app bundle runs and showed the
// classic theme for a moment. A file, not an inline script: the CSP allows only 'self'.
//
// Knows no theme names on purpose, so a cached copy cannot go stale: an unknown value matches
// no CSS block, and applyTheme() in src/lib/appTheme.ts validates it right after.
try {
  var storedTheme = localStorage.getItem('flawchess_settings_theme');
  if (storedTheme) document.documentElement.dataset.theme = storedTheme;
} catch {
  // Storage blocked: the default theme stays.
}
