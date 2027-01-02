import uploadAutofixes from '../uploadAutofixes';

const options = { projectId: '1', branch: 'release', token: 'secret' };
const className = {
  crowdinCode: 'ha',
  id: 'Quiz.title',
  translation: '{sunanAji}',
  fix: '{className}',
};
const time = {
  crowdinCode: 'vi',
  id: 'Time.opened',
  translation: 'Mở {giờ}',
  fix: 'Mở {time}',
};

function fakeCrowdin({ translations = [], approved = [], refusedText } = {}) {
  const branches = [
    { id: 1, name: 'release-old' },
    { id: 2, name: 'release' },
  ];
  const strings = [
    { id: 10, branchId: 1, identifier: 'Quiz.title' },
    { id: 20, branchId: 2, identifier: 'Quiz.title' },
    { id: 21, branchId: 2, identifier: 'Quiz.titleLong' },
    { id: 22, branchId: 2, identifier: 'Time.opened' },
  ];
  const list = items => ({ data: items.map(data => ({ data })) });

  const routes = {
    'GET branches': () => list(branches),
    'GET strings': ({ branchId, filter }) =>
      list(strings.filter(s => s.branchId === +branchId && s.identifier.includes(filter))),
    'GET translations': ({ stringId, languageId }) =>
      list(translations.filter(t => t.stringId === +stringId && t.languageId === languageId)),
    'POST translations': body => {
      if (body.text === refusedText) {
        return null;
      }
      const translation = { id: 100 + translations.length, ...body };
      translations.push(translation);
      return { data: translation };
    },
    'GET approvals': ({ stringId, languageId }) =>
      list(
        translations
          .filter(t => t.stringId === +stringId && t.languageId === languageId)
          .filter(t => approved.includes(t.id))
          .map(t => ({ translationId: t.id })),
      ),
    'POST approvals': ({ translationId }) => {
      approved.push(translationId);
      return { data: {} };
    },
  };

  jest.spyOn(global, 'fetch').mockImplementation(async (url, { method = 'GET', body } = {}) => {
    const { pathname, searchParams } = new URL(url);
    const route = routes[`${method} ${pathname.replace('/api/v2/projects/1/', '')}`];
    const result = route(body ? JSON.parse(body) : Object.fromEntries(searchParams));
    return {
      ok: Boolean(result),
      status: result ? 200 : 400,
      json: async () => result,
      text: async () => 'refused by QA check',
    };
  });

  return {
    approvedTranslations: () =>
      approved.map(id => {
        const { stringId, languageId, text } = translations.find(t => t.id === id);
        return { stringId, languageId, text };
      }),
    translations,
  };
}

describe('uploadAutofixes', () => {
  const originalFetch = global.fetch;

  beforeEach(() => {
    global.fetch = () => {};
  });

  afterEach(() => {
    jest.restoreAllMocks();
    global.fetch = originalFetch;
  });

  it('adds and approves each fix on its own string and language', async () => {
    const crowdin = fakeCrowdin();
    await uploadAutofixes([className, time], options);
    expect(crowdin.approvedTranslations()).toEqual([
      { stringId: 20, languageId: 'ha', text: '{className}' },
      { stringId: 22, languageId: 'vi', text: 'Mở {time}' },
    ]);
  });

  it('approves the suggestion already holding the text', async () => {
    const existing = { id: 5, stringId: 20, languageId: 'ha', text: '{className}' };
    const crowdin = fakeCrowdin({ translations: [existing] });
    await uploadAutofixes([className], options);
    expect(crowdin.translations).toEqual([existing]);
    expect(crowdin.approvedTranslations()).toHaveLength(1);
  });

  it('replaces the approved translation that was downloaded', async () => {
    const broken = { id: 5, stringId: 20, languageId: 'ha', text: className.translation };
    const crowdin = fakeCrowdin({ translations: [broken], approved: [5] });
    await uploadAutofixes([className], options);
    expect(crowdin.approvedTranslations()).toContainEqual({
      stringId: 20,
      languageId: 'ha',
      text: '{className}',
    });
  });

  it('keeps a correction approved since the download', async () => {
    const correction = { id: 5, stringId: 20, languageId: 'ha', text: 'Aji: {className}' };
    const crowdin = fakeCrowdin({ translations: [correction], approved: [5] });
    await expect(uploadAutofixes([className], options)).rejects.toThrow(/ha Quiz\.title/);
    expect(crowdin.translations).toEqual([correction]);
    expect(crowdin.approvedTranslations()).toHaveLength(1);
  });

  it('uploads the rest when Crowdin refuses one, and fails naming it', async () => {
    const crowdin = fakeCrowdin({ refusedText: className.fix });
    await expect(uploadAutofixes([className, time], options)).rejects.toThrow(
      /ha Quiz\.title.*refused by QA check/s,
    );
    expect(crowdin.approvedTranslations()).toEqual([
      { stringId: 22, languageId: 'vi', text: 'Mở {time}' },
    ]);
  });
});
