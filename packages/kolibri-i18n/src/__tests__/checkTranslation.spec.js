import checkTranslation from '../checkTranslation';

const fixFor = (english, translation, siblingMessages = []) =>
  checkTranslation(english, translation, siblingMessages).fix;

describe('checkTranslation', () => {
  it('passes a translation that parses and has the same arguments', () => {
    expect(
      checkTranslation(
        '{count, plural, one {{count} lesson in {name}} other {{count} lessons in {name}}}',
        '{name}: {count, plural, one {{count} leçon} other {{count} leçons}}',
      ),
    ).toBeNull();
  });

  it('names missing and unknown arguments', () => {
    expect(checkTranslation('Made visible {relativeTimeAgo}', 'Disponível há')).toEqual({
      problem: 'Missing {relativeTimeAgo}',
      fix: null,
    });
    expect(checkTranslation('{item1}, {item2}', '{Nkan akoko}, {Nkan ekeeji}')).toEqual({
      problem: 'Missing {item1}, {item2}; unknown {Nkan akoko}, {Nkan ekeeji}',
      fix: null,
    });
  });

  describe('LaTeX', () => {
    it.each([
      [
        'a multiple of pi, like $12$ pi or $2/3$ pi',
        'um múltiplo de pi, como $12\\\\ \\\\text{pi}$ ou $2/3\\\\ \\\\text{pi}$',
        'um múltiplo de pi, como $12$ pi ou $2/3$ pi',
      ],
      [
        'a multiple of pi, like 12 pi or 2/3 pi',
        'como <code>12\\\\ \\\\text{pi}</code> ou <code>2/3\\\\ \\\\text{pi}</code>',
        'como 12 pi ou 2/3 pi',
      ],
      [
        'a multiple of pi, like $12$ pi or $2/3$ pi',
        'جیسے $ $12\\\\ \\\\ٹیکسٹ{pi}$ or $2/3\\\\ \\\\ٹیکسٹ{pi}',
        'جیسے $12$ pi or $2/3$ pi',
      ],
    ])('takes the plain form from %p', (english, translation, fix) => {
      expect(fixFor(english, translation)).toBe(fix);
    });
  });

  describe('renamed argument', () => {
    it('renames every use of the one unknown argument to the one missing', () => {
      expect(
        fixFor(
          "From '{app_name}'. Open '{app_name}'.",
          "Từ {ứng dụng_tên}. Mở '{ ứng dụng_tên }'.",
        ),
      ).toBe("Từ {app_name}. Mở '{ app_name }'.");
    });

    it('renames an argument padded with a space the parser does not skip', () => {
      expect(fixFor('Hi {className}', 'Salut {\u00a0className\u00a0}')).toBe('Salut {className}');
    });

    it('leaves plural option text that matches the unknown name', () => {
      expect(
        fixFor(
          '{num, plural, one {lesson} other {lessons}}',
          '{darasi, plural, one {darasi} other {darussa}}',
        ),
      ).toBe('{num, plural, one {darasi} other {darussa}}');
    });

    it('does not rename an argument another message in the namespace uses', () => {
      expect(
        fixFor('Exponential, asymptote at y { asymptoteY }', 'Logarithm a x { asymptoteX }', [
          'Logarithm, asymptote at x { asymptoteX }',
        ]),
      ).toBeNull();
    });
  });

  describe('unmatched brace', () => {
    it.each([
      ["Joined '{facility}'", "'{{facility}' में", "'{facility}' में"],
      [
        '{name} ({number, number, integer})',
        '{name}} ({number, number, integer})',
        '{name} ({number, number, integer})',
      ],
      ['{icon} selected', 'icon} បាន', '{icon} បាន'],
      ['Seek to {startTime}', 'Fò sí {startTime lọ', 'Fò sí {startTime} lọ'],
      [
        'At {value, number, integer} {value, plural, one {question} other {questions}}',
        'आपने {{value, number, integer} {{value, plural, one {question} other {questions}} में',
        'आपने {value, number, integer} {value, plural, one {question} other {questions}} में',
      ],
    ])('fixes the braces of %p', (english, translation, fix) => {
      expect(fixFor(english, translation)).toBe(fix);
    });

    it('never deletes a matched pair', () => {
      expect(fixFor('a percent, like $12.34\\\\%$', 'като $12{,}34\\\\%$')).toBeNull();
    });

    it('does not guess which brace inside a plural is unmatched', () => {
      expect(
        fixFor(
          '{value, plural, one {question} other {questions}}',
          '{value, plural,one {}other {other {}}',
        ),
      ).toBeNull();
    });
  });

  it('proposes nothing when deleting and closing an unmatched brace both pass', () => {
    expect(fixFor('Hello {name}', 'Sannu {name {name}')).toBeNull();
  });
});
