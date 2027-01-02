const difference = require('lodash/difference');
const escapeRegExp = require('lodash/escapeRegExp');
const uniq = require('lodash/uniq');
const parser = require('intl-messageformat-parser');

const MAX_UNMATCHED_BRACES = 2;

function syntaxError(message) {
  try {
    parser.parse(message);
    return null;
  } catch (e) {
    return e;
  }
}

// In the grammar of intl-messageformat-parser 1.2.0 a backslash escapes a brace, and each
// argument sits in message text while each plural or select option sits in an argument, so a
// brace at an even depth opens an argument and one at an odd depth opens an option.
function scanBraces(message) {
  let depth = 0;
  const braces = new Map();
  for (const { 0: token, index } of message.matchAll(/\\.|[{}]/gs)) {
    if (token === '{') {
      braces.set(index, { brace: token, opensArgument: depth % 2 === 0 });
      depth++;
    } else if (token === '}') {
      braces.set(index, { brace: token });
      depth--;
    }
  }
  return { braces, surplus: depth };
}

function findArguments(message) {
  const found = [];
  for (const [index, { opensArgument }] of scanBraces(message).braces) {
    // The parser skips only these four whitespace characters; any other is part of the name.
    const match =
      opensArgument &&
      message.slice(index).match(/^(\{[ \t\n\r]*)([^{},]*[^{}, \t\n\r])[ \t\n\r]*[,}]/);
    if (match) {
      found.push({ name: match[2], start: index + match[1].length });
    }
  }
  return found;
}

function argumentNames(message) {
  return uniq(findArguments(message).map(({ name }) => name));
}

function compareArguments(english, translation) {
  const expected = argumentNames(english);
  const actual = argumentNames(translation);
  return { missing: difference(expected, actual), unknown: difference(actual, expected) };
}

function isValid(english, translation) {
  const { missing, unknown } = compareArguments(english, translation);
  return !syntaxError(translation) && !missing.length && !unknown.length;
}

function describeProblem(english, translation) {
  const { surplus } = scanBraces(translation);
  if (surplus) {
    return `Unmatched ${surplus > 0 ? '{' : '}'}`;
  }
  const { missing, unknown } = compareArguments(english, translation);
  const list = names => names.map(name => `{${name}}`).join(', ');
  const problems = [];
  if (missing.length) {
    problems.push(`missing ${list(missing)}`);
  }
  if (unknown.length) {
    problems.push(`unknown ${list(unknown)}`);
  }
  if (!problems.length) {
    problems.push(`syntax error at: ${translation.slice(syntaxError(translation).offset)}`);
  }
  const problem = problems.join('; ');
  return problem[0].toUpperCase() + problem.slice(1);
}

function plainLatex(english, translation) {
  return translation.replace(
    /(?:\$\s*)*(?:<code>)?([^\s$<>\\]+)\\+\s+\\+\p{L}+\{(\w+)\}(?:<\/code>|\$)?/gu,
    (latex, value, word) => {
      const plain = english.match(new RegExp(`\\$?${escapeRegExp(value)}\\$? ${word}`));
      return plain ? plain[0] : latex;
    },
  );
}

function renameArgument(english, translation, siblingMessages) {
  const { missing, unknown } = compareArguments(english, translation);
  if (
    missing.length !== 1 ||
    unknown.length !== 1 ||
    siblingMessages.some(message => argumentNames(message).includes(unknown[0]))
  ) {
    return translation;
  }
  return findArguments(translation)
    .filter(({ name }) => name === unknown[0])
    .reduceRight(
      (result, { name, start }) =>
        result.slice(0, start) + missing[0] + result.slice(start + name.length),
      translation,
    );
}

function fixOneBrace(message, surplus) {
  const { braces } = scanBraces(message);
  const results = [];
  let depth = 0;
  for (let i = 0; i <= message.length && depth >= 0; i++) {
    const brace = braces.get(i)?.brace;
    const before = message.slice(0, i);
    const after = message.slice(i);
    if (depth === 0 && brace === (surplus > 0 ? '{' : '}')) {
      results.push(before + after.slice(1));
    }
    if (surplus > 0 && depth === 1 && /\S$/.test(before)) {
      results.push(before + '}' + after);
    }
    if (surplus < 0 && depth === 0 && /^\S/.test(after)) {
      results.push(before + '{' + after);
    }
    if (brace) {
      depth += brace === '{' ? 1 : -1;
    }
  }
  return results;
}

function fixBraces(translation) {
  const { surplus } = scanBraces(translation);
  if (Math.abs(surplus) > MAX_UNMATCHED_BRACES) {
    return [];
  }
  let results = [translation];
  for (let i = 0; i < Math.abs(surplus); i++) {
    results = uniq(results.flatMap(result => fixOneBrace(result, surplus)));
  }
  return results;
}

/**
 * Check a translation against its English message.
 * @param {string} english - The English message.
 * @param {string} translation - The message to check.
 * @param {string[]} siblingMessages - The other English messages in the same namespace.
 * @returns {{problem: string, fix: string|null}|null} Null when the translation is valid; `fix` is
 * null when a translator has to correct it.
 */
function checkTranslation(english, translation, siblingMessages = []) {
  if (isValid(english, translation)) {
    return null;
  }
  const fixes = uniq([
    plainLatex(english, translation),
    renameArgument(english, translation, siblingMessages),
    ...fixBraces(translation),
  ]).filter(fix => isValid(english, fix));
  return {
    problem: describeProblem(english, translation),
    fix: fixes.length === 1 ? fixes[0] : null,
  };
}

module.exports = checkTranslation;
