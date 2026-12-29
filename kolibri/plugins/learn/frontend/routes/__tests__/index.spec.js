import { watch } from 'vue';
import { render, screen } from '@testing-library/vue';
import router from 'kolibri/router';
import useUser from 'kolibri/composables/useUser';
import { clearError, error, handleError } from 'kolibri/utils/appError';
import { pageLoading } from 'kolibri-common/composables/usePageLoading';
import { back, flushNavigation, navigate } from '../../__tests__/utils/navigation';
import store from '../../store';
import { ClassesPageNames, PageNames } from '../../constants';
import routes from '../index';
import app from '../../app';
import useLanguageFilter from '../../composables/useLanguageFilter';

const DEVICE_ID = 'a'.repeat(32);
const NEUTRAL = 'NEUTRAL';

const { isUserLoggedIn: mockLoggedIn, currentUserId: mockUserId } = useUser();
const mockLockrStore = {};
const mockLockrSet = jest.fn((key, value) => {
  mockLockrStore[key] = value;
});

jest.mock('lockr', () => ({
  get: jest.fn((key, missing) => (key in mockLockrStore ? mockLockrStore[key] : missing)),
  set: (...args) => mockLockrSet(...args),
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

const otherLibraryRoutes = [
  [PageNames.TOPICS_TOPIC, { id: 'topic-1' }],
  [PageNames.TOPICS_TOPIC_SEARCH, { id: 'topic-1' }],
  [PageNames.TOPICS_CONTENT, { id: 'content-1' }],
  [PageNames.EXPLORE_LIBRARIES, {}],
];

let languageFilter;
let recordedBaseLanguages;

const BaseLanguagesProbe = {
  setup() {
    languageFilter = useLanguageFilter();
    recordedBaseLanguages = [];
    watch(languageFilter.baseLanguages, value => recordedBaseLanguages.push(value), {
      flush: 'sync',
      immediate: true,
    });
    return { baseLanguages: languageFilter.baseLanguages };
  },
  template: '<output data-testid="base-languages">{{ baseLanguages }}</output>',
};

describe('learn routes', () => {
  let vueRouter;

  beforeAll(async () => {
    vueRouter = router.initRoutes([{ name: NEUTRAL, path: '/neutral' }, ...routes]);
    vueRouter.onError(() => {});
    jest.spyOn(app, 'startRootVue').mockResolvedValue();
    await app.ready();
  });

  beforeEach(async () => {
    mockLoggedIn.value = true;
    mockUserId.value = 'user-1';
    for (const key in mockLockrStore) {
      delete mockLockrStore[key];
    }
    mockLockrStore['languagePreference_user-1'] = 'es';
    store.getters.canAccessUnassignedContent = true;
    await navigate({ name: NEUTRAL });
    jest.clearAllMocks();
  });

  describe('seeding base_languages', () => {
    it('replaces a bare Library URL with one carrying the stored value', async () => {
      const historyLength = window.history.length;
      await navigate({ name: PageNames.LIBRARY });
      expect(router.currentRoute.name).toBe(PageNames.LIBRARY);
      expect(router.currentRoute.query.base_languages).toBe('es');
      expect(window.location.hash).toContain('base_languages=es');
      expect(window.history.length).toBe(historyLength + 1);
    });

    it('keeps the page left as the Back destination', async () => {
      await navigate({ name: PageNames.LIBRARY });
      await back();
      // The router only listens for popstate once an app mounts it, so this reads the URL.
      expect(window.location.hash).toBe('#/neutral');
    });

    it.each(otherLibraryRoutes)('seeds %s', async (name, params) => {
      await navigate({ name, params });
      expect(router.currentRoute.name).toBe(name);
      expect(router.currentRoute.params).toMatchObject(params);
      expect(router.currentRoute.query.base_languages).toBe('es');
    });

    it('keeps a value already on the route without writing the store', async () => {
      await navigate({ name: PageNames.LIBRARY, query: { base_languages: 'fr' } });
      expect(router.currentRoute.query.base_languages).toBe('fr');
      expect(mockLockrSet).not.toHaveBeenCalled();
    });

    it('keeps an empty value', async () => {
      await navigate({ name: PageNames.LIBRARY, query: { base_languages: '' } });
      expect(router.currentRoute.query.base_languages).toBe('');
    });

    it('reseeds a bare key', async () => {
      await navigate('/library?base_languages');
      expect(router.currentRoute.query.base_languages).toBe('es');
    });

    it('keeps other query keys', async () => {
      await navigate({ name: PageNames.LIBRARY, query: { keywords: 'cats' } });
      expect(router.currentRoute.query).toEqual({ keywords: 'cats', base_languages: 'es' });
    });

    it('carries the all-languages value of the library route being left', async () => {
      await navigate({
        name: PageNames.TOPICS_TOPIC,
        params: { id: 'topic-1' },
        query: { base_languages: '' },
      });
      render(BaseLanguagesProbe, { routes: vueRouter });
      await navigate({ name: PageNames.TOPICS_CONTENT, params: { id: 'content-1' } });
      expect(router.currentRoute.query.base_languages).toBe('');
      expect(recordedBaseLanguages).toEqual(['']);
    });

    it('carries the value across a query-only navigation into useLanguageFilter', async () => {
      render(BaseLanguagesProbe, { routes: vueRouter });
      await navigate({
        name: PageNames.TOPICS_TOPIC,
        params: { id: 'topic-1' },
        query: { base_languages: 'fr' },
      });
      await router.replace({ query: { context: 'x' } }).catch(() => {});
      await flushNavigation();
      expect(router.currentRoute.query).toEqual({ context: 'x', base_languages: 'fr' });
      expect(screen.getByTestId('base-languages')).toHaveTextContent('fr');
      await navigate({ name: PageNames.TOPICS_CONTENT, params: { id: 'content-1' } });
      expect(screen.getByTestId('base-languages')).toHaveTextContent('fr');
    });

    it('never exposes the stored value while carrying one into a bare library route', async () => {
      await navigate({
        name: PageNames.TOPICS_TOPIC,
        params: { id: 'topic-1' },
        query: { base_languages: 'fr' },
      });
      render(BaseLanguagesProbe, { routes: vueRouter });
      await navigate({ name: PageNames.TOPICS_CONTENT, params: { id: 'content-1' } });
      expect(router.currentRoute.query.base_languages).toBe('fr');
      expect(recordedBaseLanguages).toEqual(['fr']);
    });

    it('uses the stored value when the page left is not a library route', async () => {
      await navigate({ name: PageNames.BOOKMARKS, query: { base_languages: 'fr' } });
      await navigate({ name: PageNames.LIBRARY });
      expect(router.currentRoute.query.base_languages).toBe('es');
    });

    it('stops carrying the value once the seeded route is reached', async () => {
      await navigate({
        name: PageNames.TOPICS_TOPIC,
        params: { id: 'topic-1' },
        query: { base_languages: 'fr' },
      });
      render(BaseLanguagesProbe, { routes: vueRouter });
      await navigate({ name: PageNames.TOPICS_CONTENT, params: { id: 'content-1' } });
      await navigate({ name: PageNames.BOOKMARKS });
      expect(screen.getByTestId('base-languages')).toHaveTextContent('es');
    });

    it('does not seed non-library routes', async () => {
      await navigate({ name: PageNames.BOOKMARKS });
      expect(router.currentRoute.name).toBe(PageNames.BOOKMARKS);
      expect(router.currentRoute.query).toEqual({});
    });
  });

  describe('setLanguagePreference', () => {
    it("stores the value and replaces the route's, keeping other query keys", async () => {
      await navigate({
        name: PageNames.TOPICS_TOPIC,
        params: { id: 'topic-1' },
        query: { base_languages: 'fr', keywords: 'math' },
      });
      render(BaseLanguagesProbe, { routes: vueRouter });
      languageFilter.setLanguagePreference('de');
      await flushNavigation();
      expect(mockLockrStore['languagePreference_user-1']).toBe('de');
      expect(router.currentRoute.name).toBe(PageNames.TOPICS_TOPIC);
      expect(router.currentRoute.params).toMatchObject({ id: 'topic-1' });
      expect(router.currentRoute.query).toEqual({ base_languages: 'de', keywords: 'math' });
      expect(screen.getByTestId('base-languages')).toHaveTextContent('de');
    });

    it('stores and routes the all-languages value', async () => {
      await navigate({ name: PageNames.LIBRARY });
      render(BaseLanguagesProbe, { routes: vueRouter });
      languageFilter.setLanguagePreference('');
      await flushNavigation();
      expect(mockLockrStore['languagePreference_user-1']).toBe('');
      expect(router.currentRoute.query).toEqual({ base_languages: '' });
      expect(screen.getByTestId('base-languages')).toHaveTextContent(/^$/);
    });
  });

  describe('replaceRouteLanguages', () => {
    it('changes the route without writing the store', async () => {
      await navigate({ name: PageNames.LIBRARY });
      render(BaseLanguagesProbe, { routes: vueRouter });
      languageFilter.replaceRouteLanguages('');
      await flushNavigation();
      expect(router.currentRoute.query).toEqual({ base_languages: '' });
      expect(screen.getByTestId('base-languages')).toHaveTextContent(/^$/);
      expect(mockLockrSet).not.toHaveBeenCalled();
    });
  });

  describe('the page error', () => {
    afterEach(() => {
      clearError();
    });

    it('is cleared when the path changes', async () => {
      handleError('failed');
      await navigate({ name: PageNames.BOOKMARKS });
      expect(error.value).toBeNull();
    });

    it('is cleared when only the query changes', async () => {
      await navigate({ name: PageNames.LIBRARY, query: { base_languages: 'es' } });
      handleError('failed');
      await navigate({
        name: PageNames.LIBRARY,
        query: { base_languages: 'es', keywords: 'cats' },
      });
      expect(router.currentRoute.query.keywords).toBe('cats');
      expect(error.value).toBeNull();
    });

    it('is kept when only base_languages changes', async () => {
      const query = { keywords: 'cats' };
      await navigate({ name: PageNames.LIBRARY, query: { ...query, base_languages: 'es' } });
      handleError('failed');
      await navigate({ name: PageNames.LIBRARY, query: { ...query, base_languages: 'fr' } });
      expect(router.currentRoute.query).toEqual({ ...query, base_languages: 'fr' });
      expect(error.value).toBe('failed');
    });
  });

  describe('Home', () => {
    it('starts loading when entered from another route', async () => {
      pageLoading.value = false;
      await navigate({ name: PageNames.HOME });
      expect(pageLoading.value).toBe(true);
    });

    it('does not start loading on a query-only change', async () => {
      await navigate({ name: PageNames.HOME, query: { base_languages: 'es' } });
      pageLoading.value = false;
      await navigate({ name: PageNames.HOME, query: { base_languages: 'fr' } });
      expect(router.currentRoute.query.base_languages).toBe('fr');
      expect(pageLoading.value).toBe(false);
    });
  });

  describe('for a guest', () => {
    beforeEach(() => {
      mockLoggedIn.value = false;
      mockUserId.value = null;
    });

    it('redirects a remote library to the local one keeping base_languages', async () => {
      await navigate({
        name: PageNames.LIBRARY,
        params: { deviceId: DEVICE_ID },
        query: { base_languages: 'fr' },
      });
      expect(router.currentRoute.name).toBe(PageNames.LIBRARY);
      expect(router.currentRoute.params.deviceId).toBeUndefined();
      expect(router.currentRoute.query.base_languages).toBe('fr');
    });

    it('sends the root to a Library seeded from the interface language', async () => {
      await expect(router.replace({ name: PageNames.ROOT })).resolves.toBeDefined();
      await flushNavigation();
      expect(router.currentRoute.name).toBe(PageNames.LIBRARY);
      expect(router.currentRoute.query.base_languages).toBe('en');
    });

    it('redirects Explore Libraries to the Library keeping base_languages', async () => {
      await navigate({ name: PageNames.EXPLORE_LIBRARIES, query: { base_languages: 'fr' } });
      expect(router.currentRoute.name).toBe(PageNames.LIBRARY);
      expect(router.currentRoute.query.base_languages).toBe('fr');
    });
  });

  describe('without access to unassigned content', () => {
    beforeEach(() => {
      store.getters.canAccessUnassignedContent = false;
    });

    it('sends Explore Libraries to classes without setting the page name', async () => {
      await navigate({ name: PageNames.EXPLORE_LIBRARIES, query: { base_languages: 'es' } });
      expect(router.currentRoute.name).toBe(ClassesPageNames.ALL_CLASSES);
      expect(store.commit).not.toHaveBeenCalledWith('SET_PAGE_NAME', expect.anything());
    });
  });
});
