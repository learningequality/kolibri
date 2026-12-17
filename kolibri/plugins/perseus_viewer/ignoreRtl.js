// math-input's MathQuill stylesheet is LTR-only and sets no `direction`.
module.exports = function(source) {
  return `/*! rtl:begin:ignore */\n${source}\n/*! rtl:end:ignore */\n`;
};
