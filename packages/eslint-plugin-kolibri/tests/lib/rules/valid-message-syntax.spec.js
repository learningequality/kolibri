'use strict';

const RuleTester = require('eslint').RuleTester;
const rule = require('../../../lib/rules/valid-message-syntax');
const { vueLanguageOptions } = require('../../helpers');

const tester = new RuleTester({ languageOptions: vueLanguageOptions });

const errors = [{ messageId: 'invalidSyntax' }];

tester.run('valid-message-syntax', rule, {
  valid: [
    `createTranslator('NS', {
      lessons: '{count, plural, one {{count} lesson} other {{count} lessons}}',
      title: { message: 'Lessons in {className}', context: 'Shown in {class name}' },
    });`,
    'createTranslator(Component.name, Component.$trs);',
  ],
  invalid: [
    { code: "createTranslator('NS', { lessons: 'Lessons in {class name}' });", errors },
    {
      code: "createTranslator('NS', { lessons: { message: 'Lessons in {class name}', context: 'c' } });",
      errors,
    },
    { code: "createTranslator('NS', { lessons: 'Lessons in ' + `{class name}` });", errors },
    {
      code: "const strings = { lessons: 'Lessons in {class name}' }; createTranslator('NS', strings);",
      errors,
    },
    {
      filename: 'Test.vue',
      code: `<script>
        export default { name: 'Test', $trs: { lessons: 'Lessons in {class name}' } };
      </script>`,
      errors,
    },
  ],
});
