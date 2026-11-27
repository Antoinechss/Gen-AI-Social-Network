// https://docs.expo.dev/guides/using-eslint/
const { defineConfig, globalIgnores } = require('eslint/config');
const expoConfig = require('eslint-config-expo/flat');
const prettierConfig = require('eslint-config-prettier');

module.exports = defineConfig([
  globalIgnores(['dist/*', '.expo/*', 'coverage/*', 'src/api/schema.d.ts']),
  expoConfig,
  // Formatting is Prettier's job (`npm run format:check`); turn off conflicting rules.
  prettierConfig,
]);
