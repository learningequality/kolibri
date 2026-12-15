const path = require('node:path');
const fs = require('node:fs');
const os = require('node:os');
const vm = require('node:vm');
const webpack = require('webpack');

// Polyfill setImmediate for Jest environment (webpack requires it)
if (typeof setImmediate === 'undefined') {
  global.setImmediate = (fn, ...args) => setTimeout(fn, 0, ...args);
  global.clearImmediate = id => clearTimeout(id);
}

const { CDN_URL } = require('../rewritePerseusProtractor');
const buildConfig = require('../buildConfig');

function compileBundle(config) {
  return new Promise((resolve, reject) => {
    webpack(config).run((err, stats) => {
      if (err) {
        reject(err);
      } else if (stats.hasErrors()) {
        reject(new Error(stats.toString()));
      } else {
        resolve(stats);
      }
    });
  });
}

describe('rewritePerseusProtractor', () => {
  let tempDir;

  beforeAll(() => {
    tempDir = fs.mkdtempSync(path.join(os.tmpdir(), 'perseus-protractor-'));
  });

  afterAll(() => {
    fs.rmSync(tempDir, { recursive: true, force: true });
  });

  it('finds the protractor URL in the installed Perseus build', () => {
    const perseusDist = require.resolve('@khanacademy/perseus', {
      paths: [path.resolve(__dirname, '..')],
    });
    expect(fs.readFileSync(perseusDist, 'utf-8')).toContain(JSON.stringify(CDN_URL));
  });

  it('serves the bundled protractor from an ES module like Perseus 95', async () => {
    const perseusDir = path.join(tempDir, 'node_modules', '@khanacademy', 'perseus');
    fs.mkdirSync(path.join(perseusDir, 'dist'), { recursive: true });
    fs.writeFileSync(
      path.join(perseusDir, 'package.json'),
      '{"name": "@khanacademy/perseus", "type": "module", "main": "dist/index.js"}',
    );
    fs.writeFileSync(
      path.join(perseusDir, 'dist', 'index.js'),
      `export const protractorUrl = ${JSON.stringify(CDN_URL)};`,
    );
    const entryFile = path.join(tempDir, 'entry.js');
    fs.writeFileSync(
      entryFile,
      `import { protractorUrl } from '@khanacademy/perseus'; globalThis.result = protractorUrl;`,
    );
    const outputDir = path.join(tempDir, 'dist');

    await compileBundle({
      mode: 'none',
      entry: entryFile,
      output: { path: outputDir, filename: 'bundle.js', publicPath: '/static/' },
      module: {
        rules: [
          ...buildConfig.webpack_config.module.rules,
          {
            test: /\.svg$/,
            type: 'asset/resource',
            generator: { filename: '[name][ext]' },
          },
        ],
      },
    });

    const sandbox = {};
    vm.runInNewContext(fs.readFileSync(path.join(outputDir, 'bundle.js'), 'utf-8'), sandbox);
    expect(sandbox.result).toBe('/static/protractor.svg');
    expect(fs.existsSync(path.join(outputDir, 'protractor.svg'))).toBe(true);
  });
});
