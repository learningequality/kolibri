import sortedLastIndex from 'lodash/sortedLastIndex';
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

const closerCache = new WeakMap();

function closerEntry(state, close) {
  let byClose = closerCache.get(state);
  if (!byClose) {
    byClose = new Map();
    closerCache.set(state, byClose);
  }
  let entry = byClose.get(close);
  if (!entry) {
    const lines = [];
    for (let line = 0; line < state.bMarks.length - 1; line++) {
      const start = state.bMarks[line] + state.tShift[line];
      const end = state.skipSpacesBack(state.eMarks[line], start);
      if (end - close.length >= start && state.src.startsWith(close, end - close.length)) {
        lines.push(line);
      }
    }
    entry = { lines, scan: null };
    byClose.set(close, entry);
  }
  return entry;
}

// markdown-it-math 6.1.0 skips a closing line indented 4 or more characters past
// `blkIndent` (`src/rulers.js:164`).
function scanClosingLine(state, lines, startLine, endLine) {
  let index = sortedLastIndex(lines, startLine);
  while (lines[index] < endLine && state.tShift[lines[index]] - state.blkIndent >= 4) {
    index++;
  }
  return Math.min(lines[index] ?? endLine, endLine);
}

// markdown-it changes `tShift` only for the lines of a blockquote or list item
// it is entering, and pushes that container's open token before parsing inside it.
function hasClosingLine(state, close, startLine, endLine) {
  const entry = closerEntry(state, close);
  const { scan } = entry;
  const reusable =
    scan &&
    scan.blkIndent === state.blkIndent &&
    scan.endLine === endLine &&
    scan.tokenCount === state.tokens.length &&
    scan.startLine <= startLine &&
    startLine < scan.closingLine;
  if (reusable) {
    return scan.closingLine < endLine;
  }
  const closingLine = scanClosingLine(state, entry.lines, startLine, endLine);
  entry.scan = {
    blkIndent: state.blkIndent,
    endLine,
    tokenCount: state.tokens.length,
    startLine,
    closingLine,
  };
  return closingLine < endLine;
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
