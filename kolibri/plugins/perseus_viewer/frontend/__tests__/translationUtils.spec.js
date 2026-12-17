import { mockStrings as perseusMockStrings } from '@khanacademy/perseus/strings';
import { mockStrings as mathInputMockStrings } from '@khanacademy/math-input/strings';
import { createTranslator } from 'kolibri/utils/i18n';
import { wrapMathInputMessages, wrapPerseusMessages } from '../translationUtils';
import perseusTranslator from '../translator';

const strings = wrapPerseusMessages(
  createTranslator('PerseusTranslationUtilsTest', {
    plain: 'Check',
    placeholder: 'Point at { x }',
    plainWithContext: { message: 'Hint', context: 'Button label' },
    placeholderWithContext: { message: 'Point at { x }', context: 'Screen reader label' },
  }),
);

describe('wrapPerseusMessages', () => {
  it('returns messages without placeholders as strings', () => {
    expect(strings.plain).toBe('Check');
    expect(strings.plainWithContext).toBe('Hint');
  });

  it('returns messages with placeholders as functions of their arguments', () => {
    expect(strings.placeholder({ x: '3' })).toBe('Point at 3');
    expect(strings.placeholderWithContext({ x: '3' })).toBe('Point at 3');
  });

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
          untranslated: wordLabel,
        });
      } finally {
        window.Proxy = originalProxy;
      }
    });

    it('formats a translated message when both sources contain it', () => {
      expect(strings.translated({ word: 'polígono' })).toBe('Definition of: polígono');
    });

    it('falls back to an untranslated message the translator lacks', () => {
      expect(strings.untranslated({ word: 'polígono' })).toBe('polígono');
    });

    it('returns a message with a context and no placeholder as a string', () => {
      expect(strings.plainWithContext).toBe('Hint');
    });

    it('returns a message with a context and a placeholder as a function of its arguments', () => {
      expect(strings.placeholderWithContext({ x: '3' })).toBe('Point at 3');
    });
  });

  describe('with the Perseus translator', () => {
    const strings = wrapPerseusMessages(perseusTranslator);
    const calledKeys = Object.entries({ ...perseusMockStrings, ...mathInputMockStrings })
      .filter(([key, value]) => typeof value === 'function' && perseusTranslator.hasKey(key))
      .map(([key]) => key);

    it.each(calledKeys)('resolves %s, which Perseus calls, to a function', key => {
      expect(strings[key]).toEqual(expect.any(Function));
    });
  });
});

describe('Perseus plural messages', () => {
  const perseusStrings = wrapPerseusMessages(perseusTranslator);

  it.each([
    [{ used: 0, num: 500 }, '0 / 500 Characters'],
    [{ used: 1, num: 500 }, '1 / 500 Characters'],
    [{ used: 2, num: 1 }, '2 / 1 Character'],
  ])('counts characters %p as %p', (counts, text) => {
    expect(perseusStrings.characterCount(counts)).toBe(text);
  });
});

describe.each([
  ['with Proxy', window.Proxy],
  ['without Proxy', undefined],
])('wrapMathInputMessages %s', (_label, proxy) => {
  function mathInputMessages(translations) {
    const translator = { _defaultMessages: {} };
    for (const [key, message] of Object.entries(translations)) {
      translator._defaultMessages[key] = key;
      translator[`${key}$`] = () => message;
    }
    const originalProxy = window.Proxy;
    try {
      window.Proxy = proxy;
      return wrapMathInputMessages(wrapPerseusMessages(translator));
    } finally {
      window.Proxy = originalProxy;
    }
  }

  it.each([
    ['ar', { sin: 'جا', cos: 'جتا', tan: 'ظا' }, { sin: 'sin', cos: 'cos', tan: 'tan' }],
    ['pt', { sin: 'sen', cos: 'cos', tan: 'tg' }, { sin: 'sin', cos: 'cos', tan: 'tan' }],
    ['el', { sin: 'ημ', cos: 'συν', tan: 'εφ' }, { sin: 'sin', cos: 'cos', tan: 'tan' }],
  ])('in %s gives the function names math-input writes', (language, translations, names) => {
    const messages = mathInputMessages(translations);
    expect({ sin: messages.sin, cos: messages.cos, tan: messages.tan }).toEqual(names);
  });

  it('passes other messages through', () => {
    expect(mathInputMessages({ cos: 'جتا', cosine: 'جيب التمام' }).cosine).toBe('جيب التمام');
  });
});
