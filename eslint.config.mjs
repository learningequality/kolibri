import kolibriFormatConfig, { polyfills as kolibriFormatPolyfills } from 'kolibri-format/eslint.config.mjs';

const CJS_RULES = {
  'import-x/no-commonjs': 'off',
  'import-x/no-amd': 'off',
  'import-x/no-import-module-exports': 'off',
};

const polyfills = [
  ...kolibriFormatPolyfills,
  // Kolibri's polyfill bundle and the sandbox inject core-js's web.url* modules.
  'URL',
  'URLSearchParams',
];

export default [
  ...kolibriFormatConfig,

  // Node.js-only packages — remain CommonJS until they migrate to ESM
  {
    files: [
      'packages/browserslist-config-kolibri/**',
      'packages/eslint-plugin-kolibri/**',
      'packages/kolibri-build/**',
      'packages/kolibri-format/**',
      'packages/kolibri-glob/**',
      'packages/kolibri-i18n/**',
      'packages/kolibri-jest-config/**',
      'packages/kolibri-logging/**',
      'packages/kolibri-css-variables/**',
      'packages/build_kolibri_package.js',
      'kolibri/**/h5p_build/**',
      'kolibri/**/bloom_build/**',
    ],
    rules: CJS_RULES,
  },

  // Every plugin has a buildConfig.js — blanket exemption for all of them
  {
    files: ['**/buildConfig.js'],
    rules: CJS_RULES,
  },

  {
    settings: { polyfills },
  },

  {
    files: [
      'packages/eslint-plugin-kolibri/**',
      'packages/kolibri-build/**',
      'packages/kolibri-format/**',
      'packages/kolibri-glob/**',
      'packages/kolibri-i18n/**',
      'packages/kolibri-jest-config/**',
      'packages/kolibri-css-variables/**',
      'packages/build_kolibri_package.js',
      'kolibri/**/h5p_build/downloadH5PVendor.js',
      'kolibri/**/h5p_build/webpack.config.h5p.js',
      'kolibri/**/bloom_build/buildBloomPlayerVendor.js',
      'kolibri/**/bloom_build/webpack.config.bloom.js',
      '**/buildConfig.js',
    ],
    rules: { 'compat/compat': 'off' },
  },

  {
    files: ['packages/kolibri-zip/**'],
    settings: {
      polyfills: [
        ...polyfills,
        // What kolibri-zip imports fastestsmallesttextencoderdecoder for.
        'TextDecoder',
        'TextEncoder',
      ],
    },
  },

  // Auto-generated static files — too numerous to annotate individually
  {
    files: ['kolibri/**/static/**'],
    rules: CJS_RULES,
  },
];
