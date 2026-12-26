import { execFileSync } from 'node:child_process';
import path from 'node:path';
import compat from 'core-js-compat';
import { browsers } from 'browserslist-config-kolibri/cutoff';

describe('Sandbox polyfill bundle', () => {
  it('injects only polyfills that the cutoff cohort supports', () => {
    const script = `
      import { transformSync } from '@babel/core';
      const code = 'function probe(xs, values, key) { xs.toReversed(); Object.groupBy(values, key); }';
      console.log(transformSync(code).code);
    `;
    const code = execFileSync(process.execPath, ['--input-type=module', '-e', script], {
      cwd: path.resolve(__dirname, '..'),
      encoding: 'utf-8',
    });
    const emitted = Array.from(code.matchAll(/core-js\/modules\/([^'"]+)\.js/g), match => match[1]);

    expect(emitted).toContain('es.array.to-reversed');
    expect(compat({ targets: browsers, modules: emitted }).list).toEqual([]);
  });
});
