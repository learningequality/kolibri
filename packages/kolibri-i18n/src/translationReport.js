const path = require('node:path');
const groupBy = require('lodash/groupBy');
const glob = require('kolibri-glob');
const checkTranslation = require('./checkTranslation');
const { toLocale } = require('./utils');

const TICKED_FIX = /^- \[x\] \*\*/gm;

function readMessages(localeFolders, locale) {
  const files = localeFolders.flatMap(folder =>
    glob.sync(path.resolve(folder, locale, 'LC_MESSAGES', '*-messages.json')),
  );
  return Object.assign({}, ...files.map(file => require(file)));
}

function getNamespace(id) {
  return id.split('.')[0];
}

function collectFailures(localeFolders, languageInfo) {
  const english = readMessages(localeFolders, 'en');
  const idsByNamespace = groupBy(Object.keys(english), getNamespace);
  const failures = [];
  for (const language of languageInfo) {
    if (['en', 'ach-ug'].includes(language.intl_code)) {
      continue;
    }
    const locale = toLocale(language.intl_code);
    const translations = readMessages(localeFolders, locale);
    for (const id of Object.keys(english).sort()) {
      if (!translations[id]) {
        continue;
      }
      const siblingMessages = idsByNamespace[getNamespace(id)]
        .filter(siblingId => siblingId !== id)
        .map(siblingId => english[siblingId]);
      const result = checkTranslation(english[id], translations[id], siblingMessages);
      if (result) {
        failures.push({
          language: `${language.english_name} (${locale})`,
          crowdinCode: language.crowdin_code,
          id,
          english: english[id],
          translation: translations[id],
          ...result,
        });
      }
    }
  }
  return failures;
}

function renderFailure({ language, id, english, translation, problem, fix }, checkbox = '') {
  const text = [
    `English:  ${english}`,
    `Current:  ${translation}`,
    fix === null ? `Problem:  ${problem}` : `Proposed: ${fix}`,
  ].join('\n');
  const longestBackticks = Math.max(0, ...(text.match(/`+/g) || []).map(run => run.length));
  const fence = '`'.repeat(Math.max(3, longestBackticks + 1));
  return [`- ${checkbox}**${language}** \`${id}\``, fence, ...text.split('\n'), fence].join('\n  ');
}

function renderReport(failures) {
  const autofixes = failures.filter(({ fix }) => fix !== null);
  const needsTranslator = failures.filter(({ fix }) => fix === null);
  const sections = [];
  if (autofixes.length) {
    sections.push(
      '### Autofixes',
      'These translations are broken, and a rule proposes each fix. Tick the ones to accept, then run `make i18n-upload-autofixes pr=<number of this PR>` on this branch to send them to Crowdin. The next download brings them in. Running the download workflow again clears the ticks.',
      ...autofixes.map(failure => renderFailure(failure, '[ ] ')),
    );
  }
  if (needsTranslator.length) {
    sections.push(
      '### Needs a translator',
      'These translations are broken, and someone who knows the language has to correct them in Crowdin.',
      ...needsTranslator.map(failure => renderFailure(failure)),
    );
  }
  return sections.map(section => `${section}\n`).join('\n');
}

function acceptedFixes(failures, body) {
  // A browser can submit an edited PR body with CRLF line endings.
  const text = body.replace(/\r\n/g, '\n').replace(/^- \[X\]/gm, '- [x]');
  const accepted = failures.filter(
    failure => failure.fix !== null && text.includes(renderFailure(failure, '[x] ')),
  );
  const ticked = (text.match(TICKED_FIX) || []).length;
  if (ticked !== accepted.length) {
    throw new Error(
      `${ticked} ticked in the PR, but ${accepted.length} of them match the translations here. Check out the PR's branch and try again.`,
    );
  }
  return accepted;
}

module.exports = { collectFailures, renderReport, acceptedFixes };
