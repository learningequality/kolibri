import MarkdownIt from 'markdown-it';
import math from 'markdown-it-math/no-default-renderer';

const dollarDelimiters = [['$', '$']];
const paddedInlineDelimiters = [
  ['$$', '$$'],
  ['\\[', '\\]'],
  ['\\(', '\\)'],
];
const inlineDelimiters = [...dollarDelimiters, ...paddedInlineDelimiters];
const blockDelimiters = [
  ['$$', '$$'],
  ['\\[', '\\]'],
];
const displayMarkups = blockDelimiters.map(([open]) => open);

function addMathRenderers(markdown, renderFormula) {
  markdown.renderer.rules.math_inline = (tokens, index, options, env) => {
    const { content, markup } = tokens[index];
    return renderFormula(content, displayMarkups.includes(markup), env);
  };
  markdown.renderer.rules.math_block = (tokens, index, options, env) =>
    `${renderFormula(tokens[index].content, true, env)}\n`;

  // markdown-it renders an image's alt text with `renderInlineAsText`, which
  // drops tokens of any type it does not know, `math_inline` among them.
  const renderInlineAsText = markdown.renderer.renderInlineAsText;
  markdown.renderer.renderInlineAsText = function (tokens, options, env) {
    const textTokens = tokens.map(token => {
      if (token.type !== 'math_inline') {
        return token;
      }
      const [, close] = inlineDelimiters.find(([open]) => open === token.markup);
      return { type: 'text', content: token.markup + token.content + close };
    });
    return renderInlineAsText.call(this, textTokens, options, env);
  };
}

function lineText(state, line) {
  return state.src.slice(state.bMarks[line] + state.tShift[line], state.eMarks[line]).trim();
}

function endsWithCloser(state, line, close) {
  const start = state.bMarks[line] + state.tShift[line];
  const end = state.skipSpacesBack(state.eMarks[line], start);
  return end - close.length >= start && state.src.startsWith(close, end - close.length);
}

// markdown-it-math 6.1.0 skips a closing line indented 4 or more characters past
// `blkIndent` (`src/rulers.js:164`).
function hasClosingLine(state, close, startLine, endLine) {
  for (let line = startLine + 1; line < endLine; line++) {
    if (state.tShift[line] - state.blkIndent < 4 && endsWithCloser(state, line, close)) {
      return true;
    }
  }
  return false;
}

function isClosedDisplayBlock(state, startLine, endLine) {
  const opener = lineText(state, startLine);
  const delimiter = blockDelimiters.find(([open]) => opener.startsWith(open));
  if (!delimiter) {
    return true;
  }
  const [open, close] = delimiter;
  const closeIndex = opener.indexOf(close, open.length);
  if (closeIndex !== -1) {
    return closeIndex + close.length === opener.length;
  }
  return hasClosingLine(state, close, startLine, endLine);
}

// markdown-it-math's block rule accepts an opener line with text after its
// closer, and runs an unclosed block to the end of its container.
function guardDisplayBlocks(markdown, mathBlockRule) {
  markdown.block.ruler.at(
    'math_block',
    (state, startLine, endLine, silent) =>
      isClosedDisplayBlock(state, startLine, endLine) &&
      mathBlockRule(state, startLine, endLine, silent),
    { alt: ['paragraph', 'reference', 'blockquote', 'list'] },
  );
}

export function createMarkdown(renderFormula) {
  const markdown = new MarkdownIt({ html: false });
  const markdownBlockRules = new Set(markdown.block.ruler.getRules(''));
  // markdown-it-math applies `inlineAllowWhiteSpacePadding` to every delimiter
  // of one `use` call; `$` stays unpadded so "$3 and $4" stays text.
  markdown.use(math, {
    inlineDelimiters: dollarDelimiters,
    inlineEnableCloseDelimiterEscapes: true,
    blockDelimiters: '',
  });
  markdown.use(math, {
    inlineDelimiters: paddedInlineDelimiters,
    inlineAllowWhiteSpacePadding: true,
    inlineEnableCloseDelimiterEscapes: true,
    blockDelimiters,
  });
  const [mathBlockRule] = markdown.block.ruler
    .getRules('')
    .filter(rule => !markdownBlockRules.has(rule));
  guardDisplayBlocks(markdown, mathBlockRule);
  addMathRenderers(markdown, renderFormula);
  return markdown;
}

export function hasFormula(tokens) {
  return tokens.some(
    token =>
      token.type === 'math_block' || token.children?.some(child => child.type === 'math_inline'),
  );
}
