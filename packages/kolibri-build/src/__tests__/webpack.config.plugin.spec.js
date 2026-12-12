const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const _ = require('lodash');
const MiniCssExtractPlugin = require('mini-css-extract-plugin');
const webpackConfigPlugin = require('../webpack.config.plugin');
const { compileBundle, createTestFiles } = require('./utils/compile');

jest.mock('../apiSpecExportTools', () => ({
  getCoreExternals: () => ({ vue: 'kolibriCoreAppGlobal.lib.vue' }),
}));

jest.mock('kolibri-logging', () => ({
  error: () => {},
  getLogger: () => {
    return {
      error: () => {},
    };
  },
}));

jest.mock(
  'test',
  () => ({
    webpack_config: {
      entry: 'test',
    },
  }),
  { virtual: true },
);

jest.mock(
  'test_skip_message_registration',
  () => ({
    webpack_config: {
      entry: 'test',
    },
    skipMessageRegistration: true,
  }),
  { virtual: true },
);

function hasMessageRegistrationPlugin(config) {
  return config.plugins.some(plugin => plugin.constructor.name === 'MessageRegistrationPlugin');
}

function hasRTLPlugin(config) {
  return config.plugins.some(plugin => plugin.constructor.name === 'WebpackRTLPlugin');
}

function findJsRule(config) {
  return config.module.rules.find(rule => rule.loader && rule.loader.includes('swc-loader'));
}

function findStyleRule(config, filename) {
  return config.module.rules.find(rule => rule.test instanceof RegExp && rule.test.test(filename));
}

function findMiniCssExtractPlugin(config) {
  return config.plugins.find(plugin => plugin instanceof MiniCssExtractPlugin);
}

// mini-css-extract-plugin's runtime places a new stylesheet with this line only when no
// `insert` option is given.
const KEEP_PLACE = 'oldTag.parentNode.insertBefore(linkTag, oldTag.nextSibling)';

const baseData = {
  name: 'kolibri.plugin.test.test_plugin',
  bundle_id: 'test_plugin',
  stats_file: 'output.json',
  static_url_root: 'static',
  static_dir: 'kolibri/plugin/test',
  locale_data_folder: 'kolibri/locale/test',
  version: 'test',
  plugin_path: 'kolibri/plugin',
  config_path: 'test',
  index: null,
};

describe('webpackConfigPlugin', function () {
  it('compiles the core polyfill entry from the workspace root', () => {
    const root = path.resolve(__dirname, '../../../..');
    const script = `
      const { createRequire } = require('node:module');
      const configPath = require.resolve('./kolibri/core/buildConfig.js');
      const coreRequire = createRequire(configPath);
      const { webpack_config } = require(configPath).find(bundle => bundle.bundle_id === 'polyfills');
      const [{ options, include: [entry] }] = webpack_config.module.rules;
      const babel = coreRequire('@babel/core');
      const { code } = babel.transformFileSync(entry, { ...options, cwd: process.cwd() });
      if (!code.includes('core-js/modules/')) process.exitCode = 1;
    `;
    const { status, stderr } = spawnSync(process.execPath, ['-e', script], {
      cwd: root,
      encoding: 'utf-8',
      env: { ...process.env, NODE_PATH: '' },
    });
    expect(stderr).toBe('');
    expect(status).toBe(0);
  });

  let data;
  beforeEach(function () {
    data = _.clone(baseData);
  });
  describe('input is valid, bundles output', function () {
    it('should have one entry', function () {
      expect(Object.keys(webpackConfigPlugin(data).entry)).toHaveLength(1);
    });
    it('should add plugin node modules to resolve paths', function () {
      expect(webpackConfigPlugin(data).resolve.modules).toContain(
        path.join(data.plugin_path, 'node_modules'),
      );
    });
    it('should add plugin node modules first to resolve paths', function () {
      expect(webpackConfigPlugin(data).resolve.modules[0]).toEqual(
        path.join(data.plugin_path, 'node_modules'),
      );
    });
    it('should add plugin node modules to resolve loader paths', function () {
      expect(webpackConfigPlugin(data).resolveLoader.modules).toContain(
        path.join(data.plugin_path, 'node_modules'),
      );
    });
    it('should add plugin node modules first to resolve loader paths', function () {
      expect(webpackConfigPlugin(data).resolveLoader.modules[0]).toEqual(
        path.join(data.plugin_path, 'node_modules'),
      );
    });
    it('should set the name to data.name', function () {
      expect(webpackConfigPlugin(data).name).toEqual(data.name);
    });
    it('should set the output path to the correct subdir in static', function () {
      expect(webpackConfigPlugin(data).output.path).toEqual(
        path.resolve(path.join(data.static_dir, data.name)),
      );
    });
    it('should include the version in the output filename', function () {
      expect(webpackConfigPlugin(data).output.filename).toContain(data.version);
    });
    it('should include the version in the output chunk filename', function () {
      expect(webpackConfigPlugin(data).output.chunkFilename).toContain(data.version);
    });
  });

  describe('dev server public path', function () {
    it('should advertise localhost and port 3000 by default', function () {
      expect(webpackConfigPlugin(data, { devServer: true }).output.publicPath).toEqual(
        `http://localhost:3000/${data.name}/`,
      );
    });
    it('should advertise the public host and port when they are given', function () {
      expect(
        webpackConfigPlugin(data, {
          devServer: true,
          publicHost: 'kolibri.example',
          publicPort: 34567,
        }).output.publicPath,
      ).toEqual(`http://kolibri.example:34567/${data.name}/`);
    });
  });

  function expectParsedDataIsUndefined(data) {
    expect(webpackConfigPlugin(data)).toBeUndefined();
  }

  describe('input is missing name, bundles output', function () {
    it('should be undefined', function () {
      delete data.name;
      expectParsedDataIsUndefined(data);
    });
  });
  describe('input is missing config_path, bundles output', function () {
    it('should be undefined', function () {
      delete data.config_path;
      expectParsedDataIsUndefined(data);
    });
  });
  describe('input is missing stats_file, bundles output', function () {
    it('should be undefined', function () {
      delete data.stats_file;
      expectParsedDataIsUndefined(data);
    });
  });
  describe('input is missing static_dir, bundles output', function () {
    it('should be undefined', function () {
      delete data.static_dir;
      expectParsedDataIsUndefined(data);
    });
  });
  describe('input is missing plugin_path, bundles output', function () {
    it('should be undefined', function () {
      delete data.plugin_path;
      expectParsedDataIsUndefined(data);
    });
  });
  describe('input is missing version, bundles output', function () {
    it('should be undefined', function () {
      delete data.version;
      expectParsedDataIsUndefined(data);
    });
  });

  describe('message registration', function () {
    it('should include MessageRegistrationPlugin by default', function () {
      expect(hasMessageRegistrationPlugin(webpackConfigPlugin(data))).toBe(true);
    });
    it('should exclude MessageRegistrationPlugin when the bundle config sets skipMessageRegistration', function () {
      data.config_path = 'test_skip_message_registration';
      expect(hasMessageRegistrationPlugin(webpackConfigPlugin(data))).toBe(false);
    });
  });

  describe('sandbox handler bundles', function () {
    beforeEach(function () {
      data.sandbox_handler = true;
    });

    it('should exclude MessageRegistrationPlugin', function () {
      expect(hasMessageRegistrationPlugin(webpackConfigPlugin(data))).toBe(false);
    });

    it('should declare no externals, so nothing resolves against the main window', function () {
      expect(webpackConfigPlugin(data).externals).toEqual({});
    });

    it('should exclude WebpackRTLPlugin', function () {
      expect(hasRTLPlugin(webpackConfigPlugin(data))).toBe(false);
    });
  });

  describe('hot builds', function () {
    it('should give each bundle its own hot update global', function () {
      const other = { ...data, name: 'kolibri.plugin.test.other_plugin' };
      const { hotUpdateGlobal } = webpackConfigPlugin(data, { hot: true }).output;
      expect(hotUpdateGlobal).toEqual(expect.any(String));
      expect(webpackConfigPlugin(other, { hot: true }).output.hotUpdateGlobal).not.toEqual(
        hotUpdateGlobal,
      );
    });

    it('should leave the hot update global to webpack in non-hot builds', function () {
      expect(webpackConfigPlugin(data).output).not.toHaveProperty('hotUpdateGlobal');
    });

    it.each(['styles.css', 'styles.scss'])(
      'should extract %s with the MiniCssExtractPlugin loader',
      function (filename) {
        const [insertionLoader] = findStyleRule(
          webpackConfigPlugin(data, { hot: true }),
          filename,
        ).use;
        expect(insertionLoader.loader).toBe(MiniCssExtractPlugin.loader);
      },
    );

    describe('CSS chunk loading', function () {
      let tempDir;

      beforeAll(function () {
        tempDir = fs.mkdtempSync(path.join(os.tmpdir(), 'hot-css-test-'));
      });

      afterAll(function () {
        fs.rmSync(tempDir, { recursive: true, force: true });
      });

      async function compileCssRuntime(config, dirName) {
        const testDir = path.join(tempDir, dirName);
        fs.mkdirSync(testDir, { recursive: true });
        const { entryFile } = createTestFiles(testDir);
        const outputDir = path.join(testDir, 'dist');
        await compileBundle({
          mode: 'development',
          entry: entryFile,
          output: { path: outputDir, filename: 'bundle.js' },
          module: {
            rules: [
              { test: /\.css$/, use: [MiniCssExtractPlugin.loader, require.resolve('css-loader')] },
            ],
          },
          plugins: [findMiniCssExtractPlugin(config)],
        });
        return fs.readFileSync(path.join(outputDir, 'bundle.js'), 'utf-8');
      }

      it('should tag stylesheets and put a replacement after the one it replaces', async function () {
        const bundle = await compileCssRuntime(webpackConfigPlugin(data, { hot: true }), 'hot');
        expect(bundle).toContain('data-webpack-bundle');
        expect(bundle).toContain(JSON.stringify(data.name));
        expect(bundle).toContain(KEEP_PLACE);
      });

      it('should tag stylesheets with the custom insert in non-hot builds', async function () {
        const bundle = await compileCssRuntime(webpackConfigPlugin(data), 'non-hot');
        expect(bundle).toContain('data-webpack-bundle');
        expect(bundle).toContain(JSON.stringify(data.name));
        expect(bundle).not.toContain(KEEP_PLACE);
      });
    });
  });

  describe('plugin bundles', function () {
    it('should declare the core externals', function () {
      expect(webpackConfigPlugin(data).externals).toEqual({ vue: 'kolibriCoreAppGlobal.lib.vue' });
    });

    it('should include WebpackRTLPlugin', function () {
      expect(hasRTLPlugin(webpackConfigPlugin(data))).toBe(true);
    });

    it('should not inject polyfills, as they rely on the core bundle for them', function () {
      const { options } = findJsRule(webpackConfigPlugin(data, { transpile: true }));
      expect(options.env.mode).toBeUndefined();
      expect(options.isModule).toBeUndefined();
    });
  });
});
