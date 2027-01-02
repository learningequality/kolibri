import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { collectFailures, renderReport, acceptedFixes } from '../translationReport';

const languageInfo = [
  { crowdin_code: 'ach', intl_code: 'ach-ug', english_name: 'In context translation' },
  { crowdin_code: 'en', intl_code: 'en', english_name: 'English' },
  { crowdin_code: 'ha', intl_code: 'ha', english_name: 'Hausa' },
  { crowdin_code: 'pt-BR', intl_code: 'pt-br', english_name: 'Portuguese (Brazil)' },
];

const english = {
  'Quiz.noLearnersEnrolled': 'No learners enrolled in { className }',
  'Time.madeVisible': 'Made visible {relativeTimeAgo}',
  'Time.opened': 'Opened {time}',
};

describe('translation report', () => {
  let folder;

  function write(locale, bundle, messages) {
    const directory = path.join(folder, locale, 'LC_MESSAGES');
    fs.mkdirSync(directory, { recursive: true });
    fs.writeFileSync(path.join(directory, `${bundle}-messages.json`), JSON.stringify(messages));
  }

  beforeEach(() => {
    folder = fs.mkdtempSync(path.join(os.tmpdir(), 'locale-'));
    write('en', 'coach', english);
    write('en', 'learn', english);
  });

  afterEach(() => {
    fs.rmSync(folder, { recursive: true, force: true });
  });

  function writeFailures() {
    const hausa = {
      'Quiz.noLearnersEnrolled': 'Babu ɗaliban da su ka yi rajista a  {sunanAji}',
      'Time.opened': 'An buɗe {lokaci}',
      'Time.madeVisible': '',
    };
    write('ha', 'coach', hausa);
    write('ha', 'learn', hausa);
    write('pt_BR', 'coach', { 'Time.madeVisible': 'Disponível há' });
    write('ach_UG', 'coach', { 'Time.opened': 'crwdns1:0crwdne1:0' });
    return collectFailures([folder], languageInfo);
  }

  it('lists each failure once, in the list that says who fixes it', () => {
    const report = renderReport(writeFailures());
    const [autofixes, needsTranslator] = report.split('Needs a translator');

    expect(report.match(/^- /gm)).toHaveLength(3);
    expect(autofixes).toContain('Autofixes');
    expect(autofixes).toContain(
      [
        '- [ ] **Hausa (ha)** `Quiz.noLearnersEnrolled`',
        '  ```',
        '  English:  No learners enrolled in { className }',
        '  Current:  Babu ɗaliban da su ka yi rajista a  {sunanAji}',
        '  Proposed: Babu ɗaliban da su ka yi rajista a  {className}',
        '  ```',
      ].join('\n'),
    );
    expect(needsTranslator).toContain(
      [
        '- **Portuguese (Brazil) (pt_BR)** `Time.madeVisible`',
        '  ```',
        '  English:  Made visible {relativeTimeAgo}',
        '  Current:  Disponível há',
        '  Problem:  Missing {relativeTimeAgo}',
        '  ```',
      ].join('\n'),
    );
  });

  it('is empty when nothing fails', () => {
    write('ha', 'coach', { 'Time.opened': 'An buɗe {time}' });
    expect(renderReport(collectFailures([folder], languageInfo))).toBe('');
  });

  it('is written by check-translations, which succeeds despite failures', () => {
    const report = renderReport(writeFailures());
    const langInfo = path.join(folder, 'language_info.json');
    const outputFile = path.join(folder, 'report.md');
    fs.writeFileSync(langInfo, JSON.stringify(languageInfo));

    execFileSync(process.execPath, [
      path.resolve(__dirname, '../cli.js'),
      'check-translations',
      '--localeDataFolders',
      folder,
      '--lang-info',
      langInfo,
      '--output-file',
      outputFile,
    ]);

    expect(report).not.toBe('');
    expect(fs.readFileSync(outputFile, 'utf-8')).toBe(report);
  }, 30000);

  describe('acceptedFixes', () => {
    it('returns only the ticked fixes', () => {
      const failures = writeFailures();
      const body = renderReport(failures)
        .replace('- [ ] **Hausa (ha)** `Time.opened`', '- [x] **Hausa (ha)** `Time.opened`')
        .replace(/\n/g, '\r\n');

      expect(acceptedFixes(failures, body)).toEqual([
        expect.objectContaining({
          crowdinCode: 'ha',
          id: 'Time.opened',
          fix: 'An buɗe {time}',
        }),
      ]);
    });

    it('refuses a ticked fix that differs from the one in this checkout', () => {
      const failures = writeFailures();
      const body = renderReport(failures)
        .replace('- [ ] **Hausa (ha)** `Time.opened`', '- [x] **Hausa (ha)** `Time.opened`')
        .replace('Proposed: An buɗe {time}', 'Proposed: Buɗe {time}');

      expect(() => acceptedFixes(failures, body)).toThrow('1 ticked');
    });
  });
});
