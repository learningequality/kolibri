import { execFileSync } from 'node:child_process';
import path from 'node:path';
import { serialize } from 'node:v8';
import compat from 'core-js-compat';
import supportedBrowsers from 'browserslist-config-kolibri';
import { browsers } from 'browserslist-config-kolibri/cutoff';
import buildConfig from '../../buildConfig';

describe('core polyfill bundle', () => {
  beforeEach(() => {
    jest.replaceProperty(process, 'env', { ...process.env, BROWSERSLIST_IGNORE_OLD_DATA: '1' });
  });

  afterEach(() => jest.restoreAllMocks());

  it('includes exactly the polyfills the cutoff cohort supports and older targets need', () => {
    const { webpack_config: config } = buildConfig.find(bundle => bundle.bundle_id === 'polyfills');
    const { options } = config.module.rules.find(rule => rule.loader === 'babel-loader');
    const script = `
      import { deserialize } from 'node:v8';
      import { transformFileSync } from '@babel/core';

      console.log(transformFileSync(${JSON.stringify(config.entry)}, deserialize(Buffer.from(process.argv[1], 'base64'))).code);
    `;
    const code = execFileSync(
      process.execPath,
      ['--input-type=module', '-e', script, serialize(options).toString('base64')],
      { cwd: path.resolve(__dirname, '../..'), encoding: 'utf-8' },
    );
    const emitted = Array.from(code.matchAll(/core-js\/modules\/([^'"]+)\.js/g), match => match[1]);

    const { version } = options.plugins[0][1];
    const needed = compat({ targets: supportedBrowsers, version, modules: 'core-js' }).list;
    const missingAtCutoff = new Set(compat({ targets: browsers, version }).list);
    expect(emitted.sort()).toEqual(needed.filter(module => !missingAtCutoff.has(module)).sort());
  });
});
