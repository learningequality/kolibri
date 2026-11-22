import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { SourceMap } from 'node:module';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { serialize } from 'node:v8';
import { runInNewContext } from 'node:vm';
import webpack from 'webpack';
import perseusBuildConfig from '../../kolibri/plugins/perseus_viewer/buildConfig';
import guardSignalsDisposal from '../../kolibri/plugins/perseus_viewer/guardSignalsDisposal';

const perseusPluginDirectory = path.resolve(__dirname, '../../kolibri/plugins/perseus_viewer');

const source = `(function () {
  var cleanup = function () {};
  cleanup[Symbol.dispose]=cleanup;
  return cleanup;
})()`;

describe('Preact Signals disposal', () => {
  it('guards the Signals module that the Perseus bundle resolves', async () => {
    const resolver = webpack({ mode: 'production', target: 'web' }).resolverFactory.get('normal', {
      dependencyType: 'esm',
    });
    const resolve = (context, request) =>
      new Promise((resolved, rejected) =>
        resolver.resolve({}, context, request, {}, (error, result) =>
          error ? rejected(error) : resolved(result),
        ),
      );
    let modulePath = path.join(perseusPluginDirectory, 'buildConfig.js');
    for (const request of [
      '@khanacademy/perseus',
      '@dnd-kit/dom',
      '@dnd-kit/state',
      '@preact/signals-core',
    ]) {
      modulePath = await resolve(path.dirname(modulePath), request);
    }

    const outputPath = mkdtempSync(path.join(tmpdir(), 'signals-bundle-'));
    const script = `
      const { deserialize } = require('node:v8');
      const webpack = require('webpack');
      const [entry, outputPath, module] = process.argv.slice(1);
      webpack({
        mode: 'none',
        entry,
        output: { path: outputPath },
        module: deserialize(Buffer.from(module, 'base64')),
      }).run((error, stats) => {
        if (error || stats.hasErrors()) {
          console.error(error || stats.toString('errors-only'));
          process.exitCode = 1;
        }
      });
    `;
    try {
      const module = serialize(perseusBuildConfig.webpack_config.module).toString('base64');
      execFileSync(process.execPath, ['-e', script, modulePath, outputPath, module], {
        cwd: perseusPluginDirectory,
      });
      const bundle = readFileSync(path.join(outputPath, 'main.js'), 'utf8');
      const writes = bundle.match(/\[Symbol\.dispose\]=(?!=)/g) ?? [];
      const guardedWrites =
        bundle.match(/typeof Symbol\.dispose==="symbol"&&\([\w$]+\[Symbol\.dispose\]=(?!=)/g) ?? [];
      expect(writes).not.toHaveLength(0);
      expect(guardedWrites).toHaveLength(writes.length);
    } finally {
      rmSync(outputPath, { recursive: true, force: true });
    }
  });

  it.each([undefined, '{}', '{invalid'])(
    'falls back to an original map for sidecar %s',
    sidecar => {
      const directory = mkdtempSync(path.join(tmpdir(), 'signals-map-'));
      const resourcePath = path.join(directory, 'signals-core.module.js');
      const callback = jest.fn();
      const loader = {
        sourceMap: true,
        resourcePath,
        addDependency: jest.fn(),
        addMissingDependency: jest.fn(),
        callback,
      };
      try {
        if (sidecar !== undefined) writeFileSync(`${resourcePath}.map`, sidecar);
        guardSignalsDisposal.call(
          loader,
          `${source}\n//# sourceMappingURL=signals-core.module.js.map`,
        );
        const [, output, map] = callback.mock.calls[0];
        expect(runInNewContext(output, { Symbol: {} })).not.toHaveProperty('undefined');
        expect(new SourceMap(map).findEntry(0, 0)).toMatchObject({ originalSource: resourcePath });
      } finally {
        rmSync(directory, { recursive: true, force: true });
      }
    },
  );

  it('preserves the original mapping for code after a guarded assignment', () => {
    const input = 'cleanup[Symbol.dispose]=cleanup;function action() {}';
    const { OriginalSource } = webpack.sources;
    const upstreamMap = new OriginalSource(input, 'signals.ts').map();
    const callback = jest.fn();
    guardSignalsDisposal.call(
      { sourceMap: true, resourcePath: 'signals.js', callback },
      input,
      upstreamMap,
    );
    expect(callback).toHaveBeenCalledTimes(1);
    const [, output, map] = callback.mock.calls[0];
    const entry = new SourceMap(map).findEntry(0, output.indexOf('function action'));
    expect(entry).toMatchObject({
      originalSource: 'signals.ts',
      originalLine: 0,
      originalColumn: input.indexOf('function action'),
    });
  });

  it('preserves the other operands in a sequence expression', () => {
    const sequence = `(function () {
      var dispose = function () {};
      var count = 0;
      dispose[Symbol.dispose]=dispose, ++count;
      return [count, Object.keys(dispose)];
    })()`;
    expect(runInNewContext(guardSignalsDisposal(sequence), { Symbol: {} })).toEqual([1, []]);
  });

  it('does not add an undefined property when Symbol.dispose is absent', () => {
    const cleanup = runInNewContext(guardSignalsDisposal(source), { Symbol: {} });
    expect(cleanup).not.toHaveProperty('undefined');
  });

  it.each([
    'return cleanup[Symbol.dispose]=cleanup;',
    'return (0, cleanup[Symbol.dispose]=cleanup);',
  ])('rejects a disposal assignment whose result is used: %s', statement => {
    expect(() => guardSignalsDisposal(`function dispose() { ${statement} }`)).toThrow(
      'Cannot guard a Symbol.dispose assignment whose result is used',
    );
  });

  it('keeps the native disposal method when Symbol.dispose is available', () => {
    const dispose = Symbol('dispose');
    const cleanup = runInNewContext(guardSignalsDisposal(source), { Symbol: { dispose } });
    expect(cleanup[dispose]).toBe(cleanup);
  });
});
