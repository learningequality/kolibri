import { mockStrings as perseusMockStrings } from '@khanacademy/perseus/strings';
import { mockStrings as mathInputMockStrings } from '@khanacademy/math-input/strings';
import { createTranslator } from 'kolibri/utils/i18n';
import perseusTranslator from '../translator';
import { wrapPerseusMessages } from '../translationUtils';

describe('wrapPerseusMessages', () => {
  describe.each([
    ['with Proxy', window.Proxy],
    ['without Proxy', undefined],
  ])('%s', (_label, proxy) => {
    const translator = createTranslator('PerseusTranslationUtilsTest', {
      translated: 'Definition of: { word }',
      plainWithContext: { message: 'Hint', context: 'Button label' },
      placeholderWithContext: { message: 'Point at { x }', context: 'Screen reader label' },
    });
    const wordLabel = ({ word }) => word;
    let strings;

    beforeEach(() => {
      const originalProxy = window.Proxy;
      try {
        window.Proxy = proxy;
        strings = wrapPerseusMessages(translator, {
          translated: wordLabel,
        });
      } finally {
        window.Proxy = originalProxy;
      }
    });

    it('formats a translated message when both sources contain it', () => {
      expect(strings.translated({ word: 'polígono' })).toBe('Definition of: polígono');
    });

    it('returns a message with a context and no placeholder as a string', () => {
      expect(strings.plainWithContext).toBe('Hint');
    });

    it('returns a message with a context and a placeholder as a function of its arguments', () => {
      expect(strings.placeholderWithContext({ x: '3' })).toBe('Point at 3');
    });
  });

  it('uses the untranslated definition label with the release translator without Proxy', () => {
    const originalProxy = window.Proxy;
    let strings;
    try {
      window.Proxy = undefined;
      strings = wrapPerseusMessages(perseusTranslator, {
        definitionIdentifier: ({ word }) => word,
      });
    } finally {
      window.Proxy = originalProxy;
    }
    expect(strings.definitionIdentifier({ word: 'polígono' })).toBe('polígono');
  });

  describe('with the release translator', () => {
    const strings = wrapPerseusMessages(perseusTranslator);
    const calledKeys = Object.entries({ ...perseusMockStrings, ...mathInputMockStrings })
      .filter(([key, value]) => typeof value === 'function' && perseusTranslator.hasKey(key))
      .map(([key]) => key);

    it.each(calledKeys)('resolves %s, which Perseus calls, to a function', key => {
      expect(strings[key]).toEqual(expect.any(Function));
    });
  });
});
