// https://docs.expo.dev/guides/using-eslint/
const { defineConfig, globalIgnores } = require('eslint/config');
const expoConfig = require('eslint-config-expo/flat');
const prettierConfig = require('eslint-config-prettier');

module.exports = defineConfig([
  globalIgnores(['dist/*', '.expo/*', 'coverage/*', 'src/api/schema.d.ts']),
  expoConfig,
  // Formatting is Prettier's job (`npm run format:check`); turn off conflicting rules.
  prettierConfig,
  {
    // src/theme/tokens.ts is the single source of truth for colours.
    files: ['src/**/*.{ts,tsx}'],
    ignores: ['src/theme/**', 'src/**/__tests__/**', 'src/test/**'],
    rules: {
      'no-restricted-syntax': [
        'error',
        {
          selector: 'Literal[value=/^(#[0-9a-fA-F]{3,8}|rgba?\\(.*\\)|hsla?\\(.*\\))$/]',
          message: 'Use a colour from src/theme/tokens.ts instead of a literal.',
        },
        {
          selector:
            'Property[key.name=/^(color|backgroundColor|borderColor|tintColor|shadowColor|textShadowColor)$/] > Literal[value=/^(white|black|red|blue|green|gray|grey)$/i]',
          message: 'Use a colour from src/theme/tokens.ts instead of a named colour.',
        },
      ],
    },
  },
]);
