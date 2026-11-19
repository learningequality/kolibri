/* eslint-disable import-x/no-commonjs, import-x/no-amd, import-x/no-import-module-exports */
const piRegex = /text\{pi\}/g;
const piTextPlaceholder = 'text[pi]';

function replacePiText(string) {
  return string.replace(piRegex, piTextPlaceholder);
}

function revertPiText(string) {
  return string.replace(piTextPlaceholder, 'text{pi}');
}

function _getTranslatedStringOrFunction(translatorObject, key) {
  const defaultMessage = translatorObject._defaultMessages[key];
  if (defaultMessage) {
    // Do a very simple test for whether this includes any ICU message formatting placeholders
    // If it does, return a function that will call the translation function with the options
    // If it doesn't, just return the translated string
    if (/{/.test(defaultMessage.message ?? defaultMessage)) {
      return options => {
        return revertPiText(translatorObject[`${key}$`](options));
      };
    }
    return revertPiText(translatorObject[`${key}$`]());
  }
}

class PerseusMessageWrapper {
  constructor(translatorObject, untranslatedMessages) {
    Object.assign(this, untranslatedMessages);
    for (const key in translatorObject._defaultMessages) {
      Object.defineProperty(this, key, {
        enumerable: true,
        get: () =>
          _getTranslatedStringOrFunction(translatorObject, key) ?? untranslatedMessages[key],
      });
    }
  }
}

function wrapPerseusMessages(translatorObject, untranslatedMessages = {}) {
  if (window.Proxy) {
    return new Proxy(translatorObject, {
      get: function (target, prop) {
        return _getTranslatedStringOrFunction(target, prop) ?? untranslatedMessages[prop];
      },
    });
  }
  return new PerseusMessageWrapper(translatorObject, untranslatedMessages);
}

// @khanacademy/kas, which scores expression answers, parses only these names, not translations
// such as `sen` or `tg`.
const MATH_INPUT_FUNCTION_NAMES = ['sin', 'cos', 'tan'];

function wrapMathInputMessages(messages) {
  if (window.Proxy) {
    return new Proxy(messages, {
      get: function (target, prop) {
        return MATH_INPUT_FUNCTION_NAMES.includes(prop) ? prop : target[prop];
      },
    });
  }
  const functionNames = {};
  for (const name of MATH_INPUT_FUNCTION_NAMES) {
    functionNames[name] = { value: name, enumerable: true };
  }
  return Object.create(messages, functionNames);
}

module.exports = {
  replacePiText,
  revertPiText,
  wrapMathInputMessages,
  wrapPerseusMessages,
};
