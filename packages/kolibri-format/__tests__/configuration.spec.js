/*
 * The rule specs build their own configs, so they pass whether or not the rules are
 * switched on for consumers. These lint through `.stylelintrc.js` and
 * `eslint.config.mjs` themselves, so dropping a registration fails the suite.
 */

import path from 'node:path';

import {
  ROOT_DIR,
  TIMEOUT,
  lintInChildProcess,
  runInChildProcess,
} from '../stylelint/lintInChildProcess';

const configFile = path.join(ROOT_DIR, '.stylelintrc.js');

function lintThroughConfig(code, fix = false) {
  return lintInChildProcess({
    code,
    codeFilename: path.join(ROOT_DIR, 'smokeTest.scss'),
    customSyntax: 'postcss-scss',
    configFile,
    configBasedir: ROOT_DIR,
    fix,
  });
}

describe('.stylelintrc.js', () => {
  it('enables `kolibri/no-unknown-theme-custom-properties`', () => {
    const { results } = lintThroughConfig('.a { color: var(--tokens-surfase); }\n');
    const rules = results[0].warnings.map(warning => warning.rule);
    expect(rules).toContain('kolibri/no-unknown-theme-custom-properties');
  });

  it('fixes the source `v_N` version key form through it', () => {
    const { code } = lintThroughConfig('.a { color: var(--palette-grey-v_400); }\n', true);
    expect(code).toBe('.a { color: var(--palette-grey-v400); }\n');
  });

  describe('`v-bind()` in a `<style>` block', () => {
    const component = `<template>
  <div class="a"></div>
</template>

<style lang="scss" scoped>
  .a {
    color: v-bind(tint);
    background-color: v-bind(deleteHoverColor);
    border-color: v-bind('deleteHoverColor');
  }
</style>
`;

    function lintComponent(fix = false) {
      return lintInChildProcess({
        code: component,
        codeFilename: path.join(ROOT_DIR, 'SmokeTest.vue'),
        configFile,
        configBasedir: ROOT_DIR,
        fix,
      });
    }

    it('keeps the case of the bound name when fixing', () => {
      const { code } = lintComponent(true);
      expect(code).toBe(component);
    });

    it('reports no error', () => {
      const { results } = lintComponent();
      expect(results[0].warnings).toEqual([]);
    });
  });

  it('accepts a valid camelCase token name', () => {
    // `custom-property-pattern` from `stylelint-config-standard` checks `var()` usage as
    // well as declarations, so its kebab-case default reports every valid token name
    const { results } = lintThroughConfig('.a { color: var(--tokens-textDisabled); }\n');
    expect(results[0].warnings).toEqual([]);
  });

  it('reports a duplicate selector', () => {
    const { results } = lintThroughConfig('.a { top: 0; }\n\n.a { left: 0; }\n');
    const rules = results[0].warnings.map(warning => warning.rule);
    expect(rules).toContain('no-duplicate-selectors');
  });

  it('accepts `@else` on the line closing its `@if`', () => {
    const { results } = lintThroughConfig(
      '.a {\n  @if $t == 1 {\n    top: 0;\n  } @else {\n    top: 1px;\n  }\n}\n',
    );
    expect(results[0].warnings).toEqual([]);
  });
});

describe('eslint.config.mjs', () => {
  const ERROR = 2;
  const CONFIG_FILE = path.join(ROOT_DIR, 'eslint.config.mjs');
  const FILE_PATH = path.join(ROOT_DIR, 'SmokeTest.vue');

  /*
   * ESLint loads a flat config with a dynamic import, which Jest cannot do without
   * `--experimental-vm-modules`, so these helpers run it in a child process.
   */
  function inChildProcess(body, configFile = CONFIG_FILE) {
    const script = `
      import { ESLint } from 'eslint';
      const linter = new ESLint({
        cwd: ${JSON.stringify(path.dirname(configFile))},
        overrideConfigFile: ${JSON.stringify(configFile)},
      });
      const filePath = ${JSON.stringify(FILE_PATH)};
      ${body}
    `;
    return runInChildProcess(script);
  }

  function ruleSeveritiesFor(code) {
    return inChildProcess(`
      const results = await linter.lintText(${JSON.stringify(code)}, { filePath });
      console.log(
        JSON.stringify(results[0].messages.map(message => [message.ruleId, message.severity])),
      );
    `);
  }

  // the resolved entry, e.g. `[2]`, or `null` when the config sets the rule nowhere
  function configuredRule(ruleId) {
    return inChildProcess(`
      const config = await linter.calculateConfigForFile(filePath);
      console.log(JSON.stringify(config.rules[${JSON.stringify(ruleId)}] ?? null));
    `);
  }

  it('enables the two theming rules for `<style>` blocks as errors', () => {
    const severities = ruleSeveritiesFor(`<template>
  <div
    v-if="show"
    class="a"
  >
    {{ show }}
  </div>
</template>

<style lang="scss" scoped>
  .a {
    color: v-bind('themeTokens().primary');
  }
</style>
`);
    // the severity matters: `kolibri-format` gates on the error count, so a
    // warning would leave linting green with neither rule enforced
    expect(severities).toContainEqual(['kolibri/vue-no-theme-tokens-in-v-bind', ERROR]);
    expect(severities).toContainEqual(['kolibri/vue-no-root-v-if-with-style-v-bind', ERROR]);
  });

  it('enforces `kolibri/vue-no-theme-accessor-in-inline-styles`', () => {
    expect(configuredRule('kolibri/vue-no-theme-accessor-in-inline-styles')).toEqual([ERROR]);
  });

  describe('browser cutoff', () => {
    const JS_FILE = 'smokeTest.js';
    const REPO_DIR = path.resolve(ROOT_DIR, '../..');
    const REPO_CONFIG = path.join(REPO_DIR, 'eslint.config.mjs');
    const UNSUPPORTED_API = 'new IntersectionObserver(f)';
    const COMPAT_OFF_PROBE = `Object.groupBy(xs, f); ${UNSUPPORTED_API}`;
    const COMPAT_OFF_RULES = [['es-x/no-object-groupby', ERROR]];

    const REJECTED = [
      ['Object.groupBy(xs, f)', 'es-x/no-object-groupby'],
      ['xs.union(f)', 'es-x/no-set-prototype-union'],
      ['Uint8Array.fromBase64(f)', 'es-x/no-uint8array-frombase64'],
      ['xs.with(0, f)', 'es-x/no-array-prototype-with'],
      ['/(?<!a)b/.test(f)', 'es-x/no-regexp-lookbehind-assertions'],
      [UNSUPPORTED_API, 'compat/compat'],
    ];
    const ACCEPTED = ['xs.map(f).filter(f).find(f)', 'r.resize()'];
    const JEST_FILES = ['smokeTest.spec.js', '__tests__/utils/probe.js', 'test/probe.js'];
    const REPO_POLYFILLED = ['new URLSearchParams(f)', 'packages/kolibri/probe.js'];
    const REPO_NODE_FILE = 'kolibri/core/buildConfig.js';
    const REPO_BROWSER_FILES = [
      'packages/kolibri-logging/src/index.js',
      'kolibri/plugins/h5p_viewer/h5p_build/h5pBundle.js',
      'packages/browserslist-config-kolibri/needsPolyfills.js',
    ];

    function lintCases(cases, configFile) {
      const probes = cases.map(([code, filePath]) => [
        `export function probe(xs, f, r) {\n  ${code};\n}\n`,
        filePath,
      ]);
      const results = inChildProcess(
        `
        const results = [];
        for (const [code, path] of ${JSON.stringify(probes)}) {
          const [result] = await linter.lintText(code, { filePath: path });
          results.push(
            result.messages
              .filter(message => /^(es-x|compat)\\//.test(message.ruleId))
              .map(message => [message.ruleId, message.severity]),
          );
        }
        console.log(JSON.stringify(results));
      `,
        configFile,
      );
      return (code, filePath) => results[cases.findIndex(([c, f]) => c === code && f === filePath)];
    }

    let cutoffRulesFor;
    let repoCutoffRulesFor;

    beforeAll(() => {
      const packageRules = lintCases(
        [
          ...REJECTED.map(([code]) => [code, JS_FILE]),
          ...ACCEPTED.map(code => [code, JS_FILE]),
          ...JEST_FILES.map(fileName => [COMPAT_OFF_PROBE, fileName]),
        ].map(([code, fileName]) => [code, path.join(ROOT_DIR, fileName)]),
        CONFIG_FILE,
      );
      const repoRules = lintCases(
        [
          REPO_POLYFILLED,
          [COMPAT_OFF_PROBE, REPO_NODE_FILE],
          ...REPO_BROWSER_FILES.map(fileName => [UNSUPPORTED_API, fileName]),
        ].map(([code, fileName]) => [code, path.join(REPO_DIR, fileName)]),
        REPO_CONFIG,
      );
      cutoffRulesFor = (code, fileName = JS_FILE) =>
        packageRules(code, path.join(ROOT_DIR, fileName));
      repoCutoffRulesFor = (code, fileName) => repoRules(code, path.join(REPO_DIR, fileName));
    }, TIMEOUT);

    it.each(REJECTED)('rejects `%s` with %s', (code, ruleId) => {
      expect(cutoffRulesFor(code)).toEqual([[ruleId, ERROR]]);
    });

    it.each(ACCEPTED)('accepts `%s`', code => {
      expect(cutoffRulesFor(code)).toEqual([]);
    });

    it.each(JEST_FILES)('skips browser compatibility in Jest file %s', fileName => {
      expect(cutoffRulesFor(COMPAT_OFF_PROBE, fileName)).toEqual(COMPAT_OFF_RULES);
    });

    describe('through the repository root config', () => {
      it('accepts `new URLSearchParams(f)`', () => {
        expect(repoCutoffRulesFor(...REPO_POLYFILLED)).toEqual([]);
      });

      it('skips browser compatibility in Node-only files', () => {
        expect(repoCutoffRulesFor(COMPAT_OFF_PROBE, REPO_NODE_FILE)).toEqual(COMPAT_OFF_RULES);
      });

      it.each(REPO_BROWSER_FILES)(
        'checks browser compatibility in browser code at %s',
        fileName => {
          expect(repoCutoffRulesFor(UNSUPPORTED_API, fileName)).toEqual([['compat/compat', ERROR]]);
        },
      );
    });
  });
});
