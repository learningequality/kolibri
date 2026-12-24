import { createTranslator } from '../i18n';

describe('createTranslator', () => {
  const { count$ } = createTranslator('CountStrings', { count: '{count}' });

  it('renders 0 for a bare argument of 0', () => {
    expect(count$({ count: 0 })).toBe('0');
  });
});
