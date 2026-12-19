/* eslint-disable import-x/no-commonjs, import-x/no-amd, import-x/no-import-module-exports */
const baseConfig = require('kolibri-jest-config/jest.conf');

module.exports = Object.assign(baseConfig, {
  // Only match *.spec.js files - exclude utility files in __tests__ folders
  testMatch: ['**/__tests__/**/*.spec.js', '**/?(*.)spec.js'],
  // The Android build extracts a copy of the source tree here.
  modulePathIgnorePatterns: ['<rootDir>/platforms/android/'],
  // Make sure we transpile any raw vue or ES6 files
  // Pattern handles both yarn flat structure and pnpm nested structure
  transformIgnorePatterns: [
    'node_modules/(?!(\\.pnpm/(keen-ui|epubjs|kolibri-common|kolibri|kolibri-design-system|kolibri-constants|markdown-it-math|uuid)|keen-ui|epubjs|kolibri-common|kolibri|kolibri-design-system|kolibri-constants|markdown-it-math|uuid))',
  ],
  collectCoverageFrom: [
    'kolibri/**/frontend/**/*.{js,vue}',
    'packages/*/src/*.js',
    '!**/node_modules/**',
    '!**/__fixtures__/**',
  ],
});
