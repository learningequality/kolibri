/* eslint-disable import-x/no-commonjs, import-x/no-amd, import-x/no-import-module-exports */
const { browsers } = require('browserslist-config-kolibri/cutoff');
const compat = require('core-js-compat');
// Our own core-js dependency is the single source of truth for the version.
const version = require('core-js/package.json').version;

module.exports = {
  presets: ['@babel/preset-env'],
  plugins: [
    [
      'babel-plugin-polyfill-corejs3',
      {
        method: 'usage-global',
        version,
        exclude: [
          ...compat({ targets: browsers, version }).list,
          // The Babel plugin can re-emit excluded es.* modules as esnext.* aliases.
          /^esnext\./,
        ],
      },
    ],
  ],
};
