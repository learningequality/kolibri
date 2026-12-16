import { ref, readonly, provide, inject } from 'vue';
import { getLocaleNumberSymbols } from '../utils/localeNumbers';
import { normalizeNumerals } from '../utils/numeralNormalization';

const KeypadSymbol = Symbol('keypad');

// Arabic keyboards type these for the decimal, as `readLocaleNumber` reads them.
const ARABIC_DECIMAL_KEYS = ['،', ','];

const KEYPAD_KEYS = {
  '/': 'FRAC_INCLUSIVE',
  '٫': 'DECIMAL',
  '.': 'DECIMAL',
  '+': 'PLUS',
  '-': 'MINUS',
  '−': 'MINUS',
  '%': 'PERCENT',
  '٪': 'PERCENT',
  π: 'PI',
  '=': 'EQUAL',
  '>': 'GT',
  '<': 'LT',
  '^': 'EXP',
  Backspace: 'BACKSPACE',
  ArrowLeft: 'LEFT',
  ArrowRight: 'RIGHT',
  ArrowUp: 'UP',
  ArrowDown: 'DOWN',
};

// MathInput's field is a focusable div, so these scroll the page instead of moving its cursor.
const PAGE_SCROLL_KEYS = new Set(['End', 'Home', 'PageDown', 'PageUp', ' ']);

const EXPRESSION_KEYS = {
  '(': 'LEFT_PAREN',
  ')': 'RIGHT_PAREN',
  '÷': 'DIVIDE',
  '√': 'SQRT',
  '≠': 'NEQ',
  '≤': 'LEQ',
  '≥': 'GEQ',
  θ: 'THETA',
};

const EXPRESSION_TIMES_KEYS = ['×', '·'];

// Covers every key in @khanacademy/math-input's `domKeyToMathQuillKey`, digits included. When
// MathInput presses one of those itself, it resets its content, which moves the cursor out of any
// fraction or exponent.
function keypadKeyForKeyboardKey(key, language, keypadConfig, divideLabel) {
  const isExpression = keypadConfig?.keypadType === 'EXPRESSION';
  if (key === '*' || (isExpression && EXPRESSION_TIMES_KEYS.includes(key))) {
    return keypadConfig?.times ? 'TIMES' : 'CDOT';
  }
  if (KEYPAD_KEYS[key]) {
    return KEYPAD_KEYS[key];
  }
  if (/^\p{Nd}$/u.test(key)) {
    return `NUM_${normalizeNumerals(key)}`;
  }
  if (isExpression && EXPRESSION_KEYS[key]) {
    return EXPRESSION_KEYS[key];
  }
  if (isExpression && key === divideLabel) {
    return 'DIVIDE';
  }
  if (isExpression && /^[a-zA-Z]$/.test(key)) {
    return key;
  }
  const { digits, decimal } = getLocaleNumberSymbols(language);
  const decimalKeys = /[٠-٩۰-۹]/.test(digits[0]) ? [decimal, ...ARABIC_DECIMAL_KEYS] : [decimal];
  return decimalKeys.includes(key) ? 'DECIMAL' : null;
}

/**
 * Composable that owns the keypad state and exposes the KeypadAPI interface
 * expected by Perseus widgets.
 *
 * Call this in the parent component's setup(). It provides keypad state to
 * descendants via provide/inject. Child components use injectKeypad() to
 * access the keypad.
 *
 * Returns the keypadAPI (for passing to Perseus as keypadElement) and a
 * keypadContextValue (for bridging React's KeypadContext.Provider).
 * @returns {{ keypadAPI: object, keypadContextValue: object, handleKeyboardEvent: Function }}
 */
export default function useKeypad() {
  const active = ref(false);
  const cursor = ref(null);
  const keypadConfig = ref(null);
  const keyHandler = ref(null);

  function activate() {
    active.value = true;
    keypadContextValue.keypadActive = true;
  }

  function dismiss() {
    active.value = false;
    // Clear the bridge flag too, or MathInput's click-to-reshow guard
    // (focused && !keypadActive) sees it stale and only reshows on a fresh focus.
    keypadContextValue.keypadActive = false;
  }

  function configure(configuration, cb) {
    keypadConfig.value = configuration;
    if (cb) {
      setTimeout(cb);
    }
  }

  function setCursor(c) {
    cursor.value = c;
  }

  function setKeyHandler(handler) {
    keyHandler.value = handler;
  }

  function handleKeyPress(keyId) {
    if (keyHandler.value) {
      cursor.value = keyHandler.value(keyId);
    }
  }

  const keydownWasHandled = new Map();

  /**
   * On keydown, presses the keypad key a physical key types in `language` and cancels the
   * key's default action.
   * @param {KeyboardEvent} event - A keydown or keyup in a math field
   * @param {string} [language] - BCP 47 tag of the content
   * @param {string} [divideLabel] - What the keypad's divide key shows, `÷` or `:`
   * @returns {boolean} Whether a keyup's keydown pressed a keypad key or was a Ctrl or Cmd
   * shortcut, so MathInput must not press it again
   */
  function handleKeyboardEvent(event, language, divideLabel = '÷') {
    // Windows reports AltGr as Ctrl+Alt.
    const isShortcut = event.metaKey || (event.ctrlKey && !event.getModifierState('AltGraph'));
    const keyId = keyHandler.value
      ? keypadKeyForKeyboardKey(event.key, language, keypadConfig.value, divideLabel)
      : null;
    if (event.type === 'keydown') {
      keydownWasHandled.set(event.code, isShortcut || Boolean(keyId));
      if (PAGE_SCROLL_KEYS.has(event.key)) {
        event.preventDefault();
      }
      if (keyId && !isShortcut) {
        // Android WebView moves focus out of the field by spatial navigation on arrow keydowns.
        event.preventDefault();
        handleKeyPress(keyId);
      }
      return false;
    }
    const wasHandled = keydownWasHandled.get(event.code) ?? (isShortcut || Boolean(keyId));
    keydownWasHandled.delete(event.code);
    return wasHandled;
  }

  // The API object passed to Perseus as keypadElement.
  // This must remain a stable reference — Perseus stores it.
  const keypadAPI = {
    activate,
    dismiss,
    configure,
    setCursor,
    setKeyHandler,
    // getDOMNode is called by MathInput to detect clicks outside the keypad.
    // We set this later once the keypad component mounts.
    getDOMNode: () => keypadAPI._domNode || null,
    _domNode: null,
  };

  // Bridge React's KeypadContext to our Vue keypad state.
  // MathInput calls setKeypadActive(true) on focus — this must
  // reach our Vue keypad's activate/dismiss.
  const keypadContextValue = {
    keypadActive: false,
    setKeypadActive: isActive => {
      if (isActive) {
        activate();
      } else {
        dismiss();
      }
    },
    keypadElement: keypadAPI,
    setKeypadElement: () => {},
    renderer: null,
    setRenderer: () => {},
    scrollableElement: null,
    setScrollableElement: () => {},
  };

  provide(KeypadSymbol, {
    active: readonly(active),
    keypadConfig: readonly(keypadConfig),
    dismiss,
    handleKeyPress,
    activate,
    configure,
    setCursor,
    setKeyHandler,
    setDOMNode(el) {
      keypadAPI._domNode = el;
    },
  });

  return {
    keypadAPI,
    keypadContextValue,
    handleKeyboardEvent,
  };
}

/**
 * @typedef {object} KeypadContext
 * @property {import('vue').Ref<boolean>} active - True while the keypad is open
 * @property {import('vue').Ref<object>} keypadConfig - Keys and input mode to display
 * @property {() => void} dismiss - Hide the keypad
 * @property {Function} handleKeyPress - Forward a child's key press
 * @property {() => void} activate - Show the keypad
 * @property {(configuration: object, cb?: Function) => void} configure - Set keypad layout/config
 * @property {(cursor: unknown) => void} setCursor - Update the opaque cursor value
 * @property {(handler: (keyId: string) => unknown) => void} setKeyHandler - Register the
 * handler invoked on each key press; its return value becomes the new cursor
 * @property {(el: HTMLElement) => void} setDOMNode - Register the keypad DOM node
 */

/**
 * Inject keypad state provided by a parent useKeypad() call.
 * Use this in child components that need to interact with the keypad.
 * @returns {KeypadContext|undefined}
 */
export function injectKeypad() {
  return inject(KeypadSymbol);
}
