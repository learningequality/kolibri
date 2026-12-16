import { h } from 'vue';
import { render } from '@testing-library/vue';
import useKeypad from '../useKeypad';
import { expressionLayout, fractionLayout } from '../../components/NumericKeypad/keys';
import { getLocaleNumberSymbols } from '../../utils/localeNumbers';

function setUpKeypad(keypadType = 'FRACTION') {
  let keypad;
  render({
    setup() {
      keypad = useKeypad();
      return () => h('div');
    },
  });
  const keyHandler = jest.fn();
  keypad.keypadAPI.configure({ keypadType });
  keypad.keypadAPI.setKeyHandler(keyHandler);
  return {
    handleKeyboardEvent: keypad.handleKeyboardEvent,
    configure: keypad.keypadAPI.configure,
    keyHandler,
  };
}

function keyup(key, modifiers = {}) {
  return new KeyboardEvent('keyup', { key, ...modifiers });
}

function keydown(key, modifiers = {}) {
  return new KeyboardEvent('keydown', { key, cancelable: true, ...modifiers });
}

function typeKey(handleKeyboardEvent, key, language, divideLabel) {
  handleKeyboardEvent(keydown(key), language, divideLabel);
  return handleKeyboardEvent(keyup(key), language, divideLabel);
}

const EXPRESSION_ONLY_KEYS = ['×', '÷', ':', '·', '√', '≠', '≤', '≥', 'θ'];

const KEY_LABELS = {
  LT: { label: '<', ariaLabel: 'Less than sign' },
  GT: { label: '>', ariaLabel: 'Greater than sign' },
  NEQ: { label: '≠', ariaLabel: 'Not-equals sign' },
  LEQ: { label: '≤', ariaLabel: 'Less than or equal sign' },
  GEQ: { label: '≥', ariaLabel: 'Greater than or equal to sign' },
  THETA: { label: 'θ', ariaLabel: 'Theta' },
};

const TYPED_AS_LETTERS = ['SIN', 'COS', 'TAN', 'LN', 'LOG'];

const TYPED_INSTEAD_OF_LABEL = { BACKSPACE: 'Backspace', EXP: '^', FRAC: '/', NEGATIVE: '-' };

const PRESSED_KEY_IDS = { FRAC: 'FRAC_INCLUSIVE', NEGATIVE: 'MINUS' };

const LETTERS = [...'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ'];

describe('useKeypad handleKeyboardEvent', () => {
  it.each([
    ['fr', ',', 'DECIMAL'],
    ['ar-EG', '٫', 'DECIMAL'],
    ['ar-EG', '،', 'DECIMAL'],
    ['ar-EG', ',', 'DECIMAL'],
    ['fa', '٫', 'DECIMAL'],
    ['en', '٫', 'DECIMAL'],
    ['en', '.', 'DECIMAL'],
    ['fr', '.', 'DECIMAL'],
    ['ar-EG', '٠', 'NUM_0'],
    ['ar-EG', '٥', 'NUM_5'],
    ['fa', '۷', 'NUM_7'],
    ['en', '٣', 'NUM_3'],
    ['en', '३', 'NUM_3'],
    ['en', '/', 'FRAC_INCLUSIVE'],
    ['ar-EG', '/', 'FRAC_INCLUSIVE'],
    ['en', '+', 'PLUS'],
    ['en', '-', 'MINUS'],
    ['en', '*', 'CDOT'],
    ['en', '%', 'PERCENT'],
    ['en', '=', 'EQUAL'],
    ['en', '<', 'LT'],
    ['en', '>', 'GT'],
    ['en', '^', 'EXP'],
    ['en', 'Backspace', 'BACKSPACE'],
    ['en', 'ArrowLeft', 'LEFT'],
    ['en', 'ArrowRight', 'RIGHT'],
    ['en', 'ArrowUp', 'UP'],
    ['en', 'ArrowDown', 'DOWN'],
    ['fa', '٪', 'PERCENT'],
    ['en', '٪', 'PERCENT'],
    ['en', '−', 'MINUS'],
    ['en', 'π', 'PI'],
  ])('on %s content presses %s as %s', (language, key, keyId) => {
    const { handleKeyboardEvent, keyHandler } = setUpKeypad();
    expect(typeKey(handleKeyboardEvent, key, language)).toBe(true);
    expect(keyHandler.mock.calls).toEqual([[keyId]]);
  });

  it('presses overlapping keys in the order they go down', () => {
    const { handleKeyboardEvent, keyHandler } = setUpKeypad('EXPRESSION');
    handleKeyboardEvent(keydown('s', { code: 'KeyS' }), 'en');
    handleKeyboardEvent(keydown('e', { code: 'KeyE' }), 'en');
    expect(handleKeyboardEvent(keyup('e', { code: 'KeyE' }), 'en')).toBe(true);
    expect(handleKeyboardEvent(keyup('s', { code: 'KeyS' }), 'en')).toBe(true);
    expect(keyHandler.mock.calls).toEqual([['s'], ['e']]);
  });

  it('presses a held key on every repeat', () => {
    const { handleKeyboardEvent, keyHandler } = setUpKeypad();
    handleKeyboardEvent(keydown('5', { code: 'Digit5' }), 'en');
    handleKeyboardEvent(keydown('5', { code: 'Digit5', repeat: true }), 'en');
    handleKeyboardEvent(keyup('5', { code: 'Digit5' }), 'en');
    expect(keyHandler.mock.calls).toEqual([['NUM_5'], ['NUM_5']]);
  });

  it.each([
    ['-', { ctrlKey: true }],
    ['=', { ctrlKey: true }],
    ['Backspace', { ctrlKey: true }],
    ['ArrowLeft', { metaKey: true }],
    ['a', { ctrlKey: true }],
  ])('swallows %s pressed with %o', (key, modifiers) => {
    const { handleKeyboardEvent, keyHandler } = setUpKeypad();
    expect(handleKeyboardEvent(keyup(key, modifiers), 'en')).toBe(true);
    expect(keyHandler).not.toHaveBeenCalled();
  });

  it.each([
    ['-', 'Minus', { ctrlKey: true }],
    ['=', 'Equal', { metaKey: true }],
  ])('swallows %s when %s is released after the modifier in %o', (key, code, modifiers) => {
    const { handleKeyboardEvent, keyHandler } = setUpKeypad();
    expect(handleKeyboardEvent(keydown(key, { code, ...modifiers }), 'en')).toBe(false);
    expect(handleKeyboardEvent(keyup(key, { code }), 'en')).toBe(true);
    expect(keyHandler).not.toHaveBeenCalled();
  });

  it.each(['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Backspace', '5', '/'])(
    'cancels the default action of a %s keydown',
    key => {
      const { handleKeyboardEvent } = setUpKeypad();
      const event = keydown(key);
      handleKeyboardEvent(event, 'en');
      expect(event.defaultPrevented).toBe(true);
    },
  );

  it.each([
    ['End', {}],
    ['Home', {}],
    ['PageDown', {}],
    ['PageUp', {}],
    [' ', {}],
    [' ', { shiftKey: true }],
    ['End', { ctrlKey: true }],
  ])('cancels the page scroll of a %p keydown with %o without pressing a key', (key, modifiers) => {
    const { handleKeyboardEvent, keyHandler } = setUpKeypad('EXPRESSION');
    const event = keydown(key, modifiers);
    handleKeyboardEvent(event, 'en');
    expect(event.defaultPrevented).toBe(true);
    expect(keyHandler).not.toHaveBeenCalled();
  });

  it.each([
    ['ArrowRight', { ctrlKey: true }],
    ['Tab', {}],
    ['a', {}],
  ])('keeps the default action of a %s keydown with %o', (key, modifiers) => {
    const { handleKeyboardEvent } = setUpKeypad();
    const event = keydown(key, modifiers);
    handleKeyboardEvent(event, 'en');
    expect(event.defaultPrevented).toBe(false);
  });

  it('presses a key again once it is pressed without a modifier', () => {
    const { handleKeyboardEvent, keyHandler } = setUpKeypad();
    handleKeyboardEvent(keydown('-', { code: 'Minus', ctrlKey: true }), 'en');
    handleKeyboardEvent(keydown('-', { code: 'Minus' }), 'en');
    expect(handleKeyboardEvent(keyup('-', { code: 'Minus' }), 'en')).toBe(true);
    expect(keyHandler.mock.calls).toEqual([['MINUS']]);
  });

  it('presses a key pressed before the modifier and released while it is held', () => {
    const { handleKeyboardEvent, keyHandler } = setUpKeypad();
    handleKeyboardEvent(keydown('7', { code: 'Digit7' }), 'en');
    handleKeyboardEvent(keydown('Control', { code: 'ControlLeft', ctrlKey: true }), 'en');
    expect(handleKeyboardEvent(keyup('7', { code: 'Digit7', ctrlKey: true }), 'en')).toBe(true);
    expect(keyHandler.mock.calls).toEqual([['NUM_7']]);
  });

  it('presses * as TIMES when the keypad shows ×', () => {
    const { handleKeyboardEvent, configure, keyHandler } = setUpKeypad();
    configure({ times: true });
    expect(typeKey(handleKeyboardEvent, '*', 'en')).toBe(true);
    expect(keyHandler).toHaveBeenCalledWith('TIMES');
  });

  it('presses a key typed with AltGr', () => {
    const { handleKeyboardEvent, keyHandler } = setUpKeypad();
    const altGr = { ctrlKey: true, altKey: true, modifierAltGraph: true };
    expect(handleKeyboardEvent(keydown('*', { code: 'Digit8', ...altGr }), 'hu')).toBe(false);
    expect(handleKeyboardEvent(keyup('*', { code: 'Digit8', ...altGr }), 'hu')).toBe(true);
    expect(keyHandler.mock.calls).toEqual([['CDOT']]);
  });

  const altGrRows = [
    ['FRACTION', 'fa', '−', 'Equal', 'MINUS'],
    ['FRACTION', 'ar', '٪', 'Backquote', 'PERCENT'],
    ['EXPRESSION', 'ps', '÷', 'Equal', 'DIVIDE'],
  ];
  it.each([
    ...altGrRows.map(row => [
      ...row,
      'Ctrl+Alt',
      { ctrlKey: true, altKey: true, modifierAltGraph: true },
    ]),
    ...altGrRows.map(row => [...row, 'AltGraph', { modifierAltGraph: true }]),
  ])(
    'in a %s field on %s content presses %s typed with AltGr+%s as %s, AltGr reported as %s',
    (keypadType, language, key, code, keyId, _, altGr) => {
      const { handleKeyboardEvent, keyHandler } = setUpKeypad(keypadType);
      handleKeyboardEvent(keydown(key, { code, ...altGr }), language);
      expect(handleKeyboardEvent(keyup(key, { code, ...altGr }), language)).toBe(true);
      expect(keyHandler.mock.calls).toEqual([[keyId]]);
    },
  );

  it.each([
    ['en', '(', 'LEFT_PAREN', '÷'],
    ['en', ')', 'RIGHT_PAREN', '÷'],
    ['en', 'x', 'x', '÷'],
    ['fr', 'e', 'e', '÷'],
    ['en', 'X', 'X', '÷'],
    ['fa', '٪', 'PERCENT', '÷'],
    ['en', '−', 'MINUS', '÷'],
    ['en', 'π', 'PI', '÷'],
    ['fa', '÷', 'DIVIDE', '÷'],
    ['de', '÷', 'DIVIDE', ':'],
    ['en', '√', 'SQRT', '÷'],
    ['en', '≠', 'NEQ', '÷'],
    ['en', '≤', 'LEQ', '÷'],
    ['en', '≥', 'GEQ', '÷'],
    ['el', 'θ', 'THETA', '÷'],
    ['fa', '×', 'CDOT', '÷'],
    ['en', '·', 'CDOT', '÷'],
  ])(
    'in an expression field on %s content presses %s as %s with the divide key showing %s',
    (language, key, keyId, divideLabel) => {
      const { handleKeyboardEvent, keyHandler } = setUpKeypad('EXPRESSION');
      expect(typeKey(handleKeyboardEvent, key, language, divideLabel)).toBe(true);
      expect(keyHandler.mock.calls).toEqual([[keyId]]);
    },
  );

  it.each(['×', '·'])('in an expression field presses %s as TIMES when the keypad shows ×', key => {
    const { handleKeyboardEvent, configure, keyHandler } = setUpKeypad();
    configure({ keypadType: 'EXPRESSION', times: true });
    expect(typeKey(handleKeyboardEvent, key, 'en')).toBe(true);
    expect(keyHandler.mock.calls).toEqual([['TIMES']]);
  });

  it('in an expression field presses : as DIVIDE when the divide key shows :', () => {
    const { handleKeyboardEvent, keyHandler } = setUpKeypad('EXPRESSION');
    expect(typeKey(handleKeyboardEvent, ':', 'de', ':')).toBe(true);
    expect(keyHandler.mock.calls).toEqual([['DIVIDE']]);
  });

  it('in an expression field leaves : to Perseus when the divide key shows ÷', () => {
    const { handleKeyboardEvent, keyHandler } = setUpKeypad('EXPRESSION');
    expect(typeKey(handleKeyboardEvent, ':', 'en')).toBe(false);
    expect(keyHandler).not.toHaveBeenCalled();
  });

  it.each(['x', '(', ...EXPRESSION_ONLY_KEYS])('in a number field leaves %s to Perseus', key => {
    const { handleKeyboardEvent, keyHandler } = setUpKeypad();
    expect(typeKey(handleKeyboardEvent, key, 'de', ':')).toBe(false);
    expect(keyHandler).not.toHaveBeenCalled();
  });

  it.each([
    ['en', ','],
    ['en', '،'],
    ['fr', '،'],
    ['fr', 'é'],
    ['en', 'Shift'],
    ['en', 'Enter'],
  ])('on %s content leaves %s to Perseus', (language, key) => {
    const { handleKeyboardEvent, keyHandler } = setUpKeypad();
    expect(typeKey(handleKeyboardEvent, key, language)).toBe(false);
    expect(keyHandler).not.toHaveBeenCalled();
  });

  describe.each(['en', 'fa'])('on %s content', language => {
    const symbols = getLocaleNumberSymbols(language);
    const keypads = [
      ['FRACTION', false, '÷', fractionLayout(symbols)],
      ...[false, true].flatMap(useTimes =>
        ['÷', ':'].map(divideLabel => [
          'EXPRESSION',
          useTimes,
          divideLabel,
          expressionLayout(symbols, useTimes, divideLabel, {
            buttonSets: ['trig', 'logarithms', 'basic relations', 'advanced relations'],
            extraKeys: [...LETTERS, 'THETA', 'PI'],
            keyLabels: KEY_LABELS,
          }),
        ]),
      ),
    ];
    it.each(keypads)(
      'types every key of the %s keypad with times %s and divide %s',
      (keypadType, times, divideLabel, keys) => {
        const pressed = keys
          .filter(({ id }) => !TYPED_AS_LETTERS.includes(id))
          .map(({ id, label }) => {
            const { handleKeyboardEvent, configure, keyHandler } = setUpKeypad();
            configure({ keypadType, times });
            typeKey(
              handleKeyboardEvent,
              TYPED_INSTEAD_OF_LABEL[id] ?? label,
              language,
              divideLabel,
            );
            return [id, keyHandler.mock.calls.flat()];
          });
        expect(Object.fromEntries(pressed)).toEqual(
          Object.fromEntries(pressed.map(([id]) => [id, [PRESSED_KEY_IDS[id] ?? id]])),
        );
      },
    );
  });
});
