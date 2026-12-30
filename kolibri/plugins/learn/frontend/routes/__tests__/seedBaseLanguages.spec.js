import Vue from 'vue';
import { flushNavigation } from '../../__tests__/utils/navigation';
import { PageNames } from '../../constants';

// Page loads reload Learn's modules, not Vue's: the Jest setup configures one copy of Vue.
const vueModule = jest.requireActual('vue');
const vueRouterModule = jest.requireActual('vue-router');
jest.doMock('vue', () => vueModule);
jest.doMock('vue-router', () => vueRouterModule);

const mockI18n = { currentLanguage: 'en' };
jest.mock('kolibri/utils/i18n', () => ({
  __esModule: true,
  ...jest.requireActual('kolibri/utils/i18n'),
  get currentLanguage() {
    return mockI18n.currentLanguage;
  },
}));

const mockLockrStore = {};
jest.mock('lockr', () => ({
  get: jest.fn((key, missing) => (key in mockLockrStore ? mockLockrStore[key] : missing)),
  set: jest.fn((key, value) => {
    mockLockrStore[key] = value;
  }),
}));

jest.mock('kolibri/composables/useUser', () => {
  const { ref } = jest.requireActual('vue');
  const { useUserMock } = jest.requireActual('kolibri/composables/__mocks__/useUser');
  const isUserLoggedIn = ref(true);
  const currentUserId = ref('user-1');
  return {
    __esModule: true,
    default: () => ({ ...useUserMock(), isUserLoggedIn, currentUserId }),
  };
});

jest.mock('kolibri/heartbeat', () => ({
  startPolling: jest.fn(() => Promise.resolve()),
}));
jest.mock('../../store', () => ({
  state: { allowGuestAccess: true },
  getters: { canAccessUnassignedContent: true },
  dispatch: jest.fn(),
  commit: jest.fn(),
}));
jest.mock('kolibri-common/composables/useChannels');
jest.mock('../classesRoutes', () => [{ name: 'ALL_CLASSES', path: '/classes' }]);
jest.mock('../../../../qti_viewer/frontend/sandbox', () => ({ sandboxRoutes: [] }));
jest.mock('../../views/LearnIndex', () => ({ name: 'LearnIndex', render: () => null }));
jest.mock('../../views/LibraryPage', () => ({ name: 'LibraryPage', render: () => null }));
jest.mock('../../views/HomePage', () => ({ name: 'HomePage', render: () => null }));
jest.mock('../../views/TopicsPage', () => ({ name: 'TopicsPage', render: () => null }));
jest.mock('../../views/TopicsContentPage', () => ({
  name: 'TopicsContentPage',
  render: () => null,
}));
jest.mock('../../views/ContentUnavailablePage', () => ({
  name: 'ContentUnavailablePage',
  render: () => null,
}));
jest.mock('../../views/BookmarkPage.vue', () => ({ name: 'BookmarkPage', render: () => null }));
jest.mock('../../views/ExploreLibrariesPage', () => ({
  name: 'ExploreLibrariesPage',
  render: () => null,
}));

let unloadPage = () => {};

/* eslint-disable global-require */
async function loadPage({ hash, interfaceLanguage, isGuest = false }) {
  unloadPage();
  window.location.hash = hash;
  mockI18n.currentLanguage = interfaceLanguage;
  let page, pageRouter, pageRoutes, useFilter;
  jest.isolateModules(() => {
    require('kolibri/composables/useUser').default().isUserLoggedIn.value = !isGuest;
    page = require('../../app').default;
    pageRouter = require('kolibri/router').default;
    pageRoutes = require('../index').default;
    useFilter = require('../../composables/useLanguageFilter').default;
  });
  jest.spyOn(page, 'startRootVue').mockResolvedValue();
  await page.ready();
  let filter;
  const root = new Vue({
    router: pageRouter.initRoutes(pageRoutes),
    setup() {
      filter = useFilter();
      return () => null;
    },
  }).$mount();
  unloadPage = () => root.$destroy();
  await flushNavigation();
  return {
    choose(value) {
      filter.setLanguagePreference(value);
      return flushNavigation();
    },
    showAllLanguages() {
      filter.replaceRouteLanguages('');
      return flushNavigation();
    },
    navigate(location) {
      return pageRouter.push(location).then(flushNavigation);
    },
    back() {
      const popped = new Promise(resolve => {
        window.addEventListener('popstate', resolve, { once: true });
      });
      window.history.back();
      return popped.then(flushNavigation);
    },
    query: () => pageRouter.currentRoute.query,
  };
}
/* eslint-enable global-require */

describe('seedBaseLanguages on a page load', () => {
  const HASH = '#/library';

  beforeEach(() => {
    for (const key in mockLockrStore) {
      delete mockLockrStore[key];
    }
    window.sessionStorage.clear();
    // vue-router 3.6.5 warns that addRoutes, which kolibri/router calls, is deprecated.
    jest.spyOn(console, 'warn').mockImplementation(() => {});
    // Vue 2.7.16 greets the console each time a copy of it loads in development.
    jest.spyOn(console, 'info').mockImplementation(() => {});
  });

  afterEach(() => {
    unloadPage();
    jest.restoreAllMocks();
    mockI18n.currentLanguage = 'en';
  });

  function switchInterfaceLanguage(options) {
    return loadPage({ ...options, hash: window.location.hash });
  }

  describe.each([
    ['a learner', false],
    ['a guest', true],
  ])('for %s', (_, isGuest) => {
    it('follows a new interface language until a language is chosen', async () => {
      const page = await loadPage({
        hash: `${HASH}?keywords=cats`,
        interfaceLanguage: 'en',
        isGuest,
      });
      expect(page.query()).toEqual({ keywords: 'cats', base_languages: 'en' });
      const reloaded = await switchInterfaceLanguage({ interfaceLanguage: 'es-419', isGuest });
      expect(reloaded.query()).toEqual({ keywords: 'cats', base_languages: 'es' });
    });

    it.each(['fr', 'en', ''])('keeps the chosen "%s" in a new interface language', async value => {
      const page = await loadPage({ hash: HASH, interfaceLanguage: 'en', isGuest });
      await page.choose(value);
      const reloaded = await switchInterfaceLanguage({ interfaceLanguage: 'es-419', isGuest });
      expect(reloaded.query()).toEqual({ base_languages: value });
    });

    it.each(['es', ''])('keeps the chosen "%s" after Back within a page', async value => {
      const page = await loadPage({
        hash: `${HASH}?keywords=water`,
        interfaceLanguage: 'en',
        isGuest,
      });
      await page.navigate({ name: PageNames.LIBRARY });
      await page.choose(value);
      await page.back();
      expect(page.query()).toEqual({ keywords: 'water', base_languages: value });
    });

    it('keeps the choice after a folder shows all languages and Back to the Library', async () => {
      const page = await loadPage({ hash: HASH, interfaceLanguage: 'en', isGuest });
      await page.navigate({ name: PageNames.TOPICS_TOPIC, params: { id: 'audio' } });
      await page.navigate({ name: PageNames.LIBRARY });
      await page.choose('fr');
      await page.back();
      await page.showAllLanguages();
      await page.back();
      expect(page.query()).toEqual({ base_languages: 'fr' });
    });

    it('honours a shared link opened again after another language is chosen', async () => {
      const link = { name: PageNames.LIBRARY, query: { keywords: 'cats', base_languages: 'fr' } };
      const page = await loadPage({ hash: HASH, interfaceLanguage: 'en', isGuest });
      await page.navigate(link);
      await page.choose('es');
      await page.navigate(link);
      expect(page.query()).toEqual(link.query);
    });
  });

  it('keeps a choice a guest made before returning to a bare Library URL', async () => {
    const page = await loadPage({ hash: HASH, interfaceLanguage: 'en', isGuest: true });
    await page.choose('fr');
    await page.navigate({ name: PageNames.BOOKMARKS });
    await page.navigate({ name: PageNames.LIBRARY });
    const reloaded = await switchInterfaceLanguage({ interfaceLanguage: 'es-419', isGuest: true });
    expect(reloaded.query()).toEqual({ base_languages: 'fr' });
  });

  it('follows a new interface language after Back to the page before a switch', async () => {
    const page = await loadPage({ hash: HASH, interfaceLanguage: 'en' });
    const englishHash = window.location.hash;
    expect(page.query()).toEqual({ base_languages: 'en' });
    await switchInterfaceLanguage({ interfaceLanguage: 'es-419' });
    await loadPage({ hash: englishHash, interfaceLanguage: 'en' });
    const reloaded = await switchInterfaceLanguage({ interfaceLanguage: 'fr-fr' });
    expect(reloaded.query()).toEqual({ base_languages: 'fr' });
  });

  it("keeps a learner's choice after Back to the page before a switch", async () => {
    await loadPage({ hash: HASH, interfaceLanguage: 'en' });
    const englishHash = window.location.hash;
    const page = await switchInterfaceLanguage({ interfaceLanguage: 'es-419' });
    await page.choose('es,ar');
    const back = await loadPage({ hash: englishHash, interfaceLanguage: 'en' });
    expect(back.query()).toEqual({ base_languages: 'es,ar' });
  });

  it('follows a new interface language after a reload elsewhere and Back', async () => {
    const page = await loadPage({ hash: HASH, interfaceLanguage: 'en' });
    const library = { name: PageNames.LIBRARY, query: page.query() };
    const bookmarks = await loadPage({ hash: '#/bookmarks', interfaceLanguage: 'en' });
    await bookmarks.navigate(library);
    const reloaded = await switchInterfaceLanguage({ interfaceLanguage: 'es-419' });
    expect(reloaded.query()).toEqual({ base_languages: 'es' });
  });

  it('keeps the language of a shared link', async () => {
    const page = await loadPage({ hash: HASH, interfaceLanguage: 'en' });
    await page.navigate({ name: PageNames.LIBRARY, query: { base_languages: 'fr' } });
    const reloaded = await switchInterfaceLanguage({ interfaceLanguage: 'es-419' });
    expect(reloaded.query()).toEqual({ base_languages: 'fr' });
  });
});
