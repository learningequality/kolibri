import { get, set } from '@vueuse/core';
import Vue, { nextTick, ref, defineComponent, h } from 'vue';
import { render } from '@testing-library/vue';
import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
import { Categories, ContentNodeKinds, LearningActivities } from 'kolibri/constants';
import { coreString, coreStrings } from 'kolibri/uiText/commonCoreStrings';
import useUser, { useUserMock } from 'kolibri/composables/useUser'; // eslint-disable-line
import { useRoute, useRouter } from 'vue-router/composables'; // eslint-disable-line
import Modalities from 'kolibri-constants/Modalities';
import { searchAndFilterStrings } from 'kolibri-common/strings/searchAndFilterStrings';
import useBaseSearch, { injectBaseSearch } from '../useBaseSearch';

const mockSendPoliteMessage = jest.fn();

jest.mock('kolibri/utils/i18n', () => ({
  ...jest.requireActual('kolibri/utils/i18n'),
  currentLanguage: 'es-419',
}));

jest.mock('kolibri/composables/useUser');
jest.mock('vue-router/composables', () => ({
  useRoute: jest.fn(),
  useRouter: jest.fn(),
}));
jest.mock('kolibri-design-system/lib/composables/useKLiveRegion', () => ({
  __esModule: true,
  default: jest.fn(() => ({
    sendPoliteMessage: mockSendPoliteMessage,
    sendAssertiveMessage: jest.fn(),
  })),
}));

const name = 'not important';

function prep(query = {}, descendant = null, filters = null, options = {}) {
  const mockRoute = Vue.observable({ query, name });
  const mockRouter = { push: jest.fn().mockReturnValue(Promise.resolve()) };
  useRoute.mockReturnValue(mockRoute);
  useRouter.mockReturnValue(mockRouter);
  return {
    ...useBaseSearch({ descendant, filters, ...options }),
    router: mockRouter,
    mockRoute,
  };
}

function pendingResponse() {
  let resolve;
  let reject;
  const promise = new Promise((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

// injectBaseSearch's helpers are provide-only, so drive them from a child of
// a component that called useBaseSearch, with a router that updates the route.
function mountSearch(options = {}, query = {}) {
  const mockRoute = Vue.observable({ query, name });
  const mockRouter = {
    push: jest.fn(next => {
      mockRoute.query = { ...next.query };
      return Promise.resolve();
    }),
  };
  useRoute.mockReturnValue(mockRoute);
  useRouter.mockReturnValue(mockRouter);
  let api = null;
  const Child = defineComponent({
    setup() {
      api = injectBaseSearch();
      return () => h('div');
    },
  });
  const Parent = defineComponent({
    setup() {
      useBaseSearch(options);
      return () => h(Child);
    },
  });
  const utils = render(Parent);
  return { getApi: () => api, ...utils };
}

describe(`useBaseSearch`, () => {
  beforeEach(() => {
    ContentNodeResource.list = jest.fn();
    ContentNodeResource.list.mockReturnValue(Promise.resolve({}));
    useUser.mockImplementation(() => useUserMock());
  });
  describe(`searchTerms computed ref`, () => {
    it(`returns an object with all relevant keys when query params are empty`, () => {
      const { searchTerms } = prep();
      expect(get(searchTerms)).toEqual({
        accessibility_labels: {},
        categories: {},
        grade_levels: {},
        learner_needs: {},
        learning_activities: {},
        keywords: '',
      });
    });
    it(`returns an object with all relevant keys when query params have other keys`, () => {
      const { searchTerms } = prep({
        search: {
          this: true,
        },
        keyword: 'how about this?',
      });
      expect(get(searchTerms)).toEqual({
        accessibility_labels: {},
        categories: {},
        grade_levels: {},
        learner_needs: {},
        learning_activities: {},
        keywords: '',
      });
    });
    it(`returns an object with all relevant keys when query params are specified`, () => {
      const { searchTerms } = prep({
        accessibility_labels: 'test1,test2',
        keywords: 'I love paris in the springtime!',
        categories: 'notatest,reallynotatest,absolutelynotatest',
        grade_levels: 'lowerprimary,uppersecondary,adult',
        languages: 'ar-jk,en-pr,en-gb',
        learner_needs: 'internet,pencil,rolodex',
        learning_activities: 'watch',
      });
      expect(get(searchTerms)).toEqual({
        accessibility_labels: {
          test1: true,
          test2: true,
        },
        categories: {
          notatest: true,
          reallynotatest: true,
          absolutelynotatest: true,
        },
        grade_levels: {
          lowerprimary: true,
          uppersecondary: true,
          adult: true,
        },
        learner_needs: {
          internet: true,
          pencil: true,
          rolodex: true,
        },
        learning_activities: {
          watch: true,
        },
        keywords: 'I love paris in the springtime!',
      });
    });
    it(`setting relevant keys will result in a router push`, () => {
      const { searchTerms, router } = prep();
      set(searchTerms, {
        keywords: 'test',
        categories: {
          cat1: true,
          cat2: true,
        },
      });
      expect(router.push).toHaveBeenCalledWith({
        name,
        query: {
          keywords: 'test',
          categories: 'cat1,cat2',
        },
      });
    });
    it(`removing keys will be propagated to the router`, () => {
      const { searchTerms, router } = prep({
        keywords: 'test',
        categories: 'cat1,cat2',
        grade_levels: 'level1',
      });
      set(searchTerms, {
        keywords: '',
        categories: {
          cat2: true,
        },
      });
      expect(router.push).toHaveBeenCalledWith({
        name,
        query: {
          categories: 'cat2',
        },
      });
    });
    it(`setting keywords to null will be propagated to the router`, () => {
      const { searchTerms, router } = prep({
        keywords: 'test',
        categories: 'cat1,cat2',
        grade_levels: 'level1',
      });
      set(searchTerms, {
        keywords: null,
        categories: {
          cat2: true,
        },
      });
      expect(router.push).toHaveBeenCalledWith({
        name,
        query: {
          categories: 'cat2',
        },
      });
    });
    it.each(['languages', 'channels'])(
      `setting search terms drops the retired %s param from the URL`,
      retiredKey => {
        const { searchTerms, router } = prep({ [retiredKey]: 'es', other: 'kept' });
        set(searchTerms, {
          categories: {
            cat1: true,
          },
        });
        expect(router.push).toHaveBeenCalledWith({
          name,
          query: {
            categories: 'cat1',
            other: 'kept',
          },
        });
      },
    );
  });
  describe('displayingSearchResults computed property', () => {
    const searchKeys = [
      'learning_activities',
      'categories',
      'learner_needs',
      'accessibility_labels',
      'grade_levels',
    ];
    it.each(searchKeys)('should be true when there are any values for %s', key => {
      const { displayingSearchResults } = prep({
        [key]: 'test1,test2',
      });
      expect(get(displayingSearchResults)).toBe(true);
    });
    it('should be false when the only value is for languages', () => {
      const { displayingSearchResults } = prep({ languages: 'es' });
      expect(get(displayingSearchResults)).toBe(false);
    });
    it('should be true when there is a value for keywords', () => {
      const { displayingSearchResults } = prep({
        keywords: 'testing testing one two three',
      });
      expect(get(displayingSearchResults)).toBe(true);
    });
  });
  describe('course search params', () => {
    async function searchParams() {
      const { mockRoute } = prep();
      mockRoute.query = { categories: 'test1' };
      await nextTick();
      const call = ContentNodeResource.list.mock.calls.find(([params]) => params.categories);
      return call[0];
    }

    it('includes courses for a user with a role', async () => {
      useUser.mockImplementation(() => useUserMock({ hasRole: true }));
      const params = await searchParams();
      expect(params.exclude_modalities).toBeNull();
      expect(params.exclude_course_ancestry).toBe(false);
    });

    it('excludes courses on a learn-only device, even for a user with a role', async () => {
      useUser.mockImplementation(() => useUserMock({ hasRole: true, isLearnerOnlyImport: true }));
      const params = await searchParams();
      expect(params.exclude_modalities).toEqual(Modalities.COURSE);
      expect(params.exclude_course_ancestry).toBe(true);
      // Coach content is not gated on the device being a learn-only device.
      expect(params.include_coach_content).toBe(true);
    });
  });
  describe('search method', () => {
    it('should call ContentNodeResource.list when searchTerms changes', async () => {
      const { mockRoute } = prep();
      ContentNodeResource.list.mockReturnValue(Promise.resolve({}));
      mockRoute.query = { categories: 'test1,test2' };
      await nextTick();
      expect(ContentNodeResource.list).toHaveBeenCalledWith({
        categories: ['test1', 'test2'],
        max_results: 25,
        include_coach_content: false,
        exclude_modalities: Modalities.COURSE,
        exclude_course_ancestry: true,
      });
    });
    it('should not call ContentNodeResource.list if there is no search', () => {
      const { search } = prep();
      ContentNodeResource.list.mockClear();
      ContentNodeResource.list.mockReturnValue(Promise.resolve({}));
      search();
      expect(ContentNodeResource.list).not.toHaveBeenCalled();
    });
    it('should clear labels and more if there is no search', () => {
      const { search, labels, more } = prep();
      set(labels, ['test']);
      set(more, { test: 'test' });
      search();
      expect(get(labels)).toBeNull();
      expect(get(more)).toBeNull();
    });
    it('should call ContentNodeResource.list if there is no search but a descendant is set', () => {
      const { search } = prep({}, ref({ tree_id: 1, lft: 10, rght: 20 }));
      ContentNodeResource.list.mockReturnValue(Promise.resolve({}));
      search();
      expect(ContentNodeResource.list).toHaveBeenCalledWith({
        tree_id: 1,
        lft__gt: 10,
        rght__lt: 20,
        max_results: 1,
        include_coach_content: false,
        exclude_modalities: Modalities.COURSE,
        exclude_course_ancestry: true,
      });
    });
    it('should call ContentNodeResource.list if there is no search but a filter is set', () => {
      const { search } = prep({}, null, { kind: ContentNodeKinds.EXERCISE });
      ContentNodeResource.list.mockReturnValue(Promise.resolve({}));
      search();
      expect(ContentNodeResource.list).toHaveBeenCalledWith({
        kind: ContentNodeKinds.EXERCISE,
        max_results: 1,
        include_coach_content: false,
        exclude_modalities: Modalities.COURSE,
        exclude_course_ancestry: true,
      });
    });
    it('should set labels and clear more if there is no search but a descendant is set', async () => {
      const { labels, more, search } = prep({}, ref({ tree_id: 1, lft: 10, rght: 20 }));
      const labelsSet = {
        available: ['labels'],
      };
      ContentNodeResource.list.mockReturnValue(Promise.resolve({ labels: labelsSet }));
      set(more, { test: 'test' });
      search();
      await nextTick();
      expect(get(more)).toBeNull();
      expect(get(labels)).toEqual(labelsSet);
    });
    it('should call ContentNodeResource.list when searchTerms exist', () => {
      const { search } = prep({ categories: 'test1,test2' });
      ContentNodeResource.list.mockReturnValue(Promise.resolve({}));
      search();
      expect(ContentNodeResource.list).toHaveBeenCalledWith({
        categories: ['test1', 'test2'],
        max_results: 25,
        include_coach_content: false,
        exclude_modalities: Modalities.COURSE,
        exclude_course_ancestry: true,
      });
    });
    it('should not send languages from the URL', () => {
      const { search } = prep({ languages: 'es', categories: 'test1' });
      search();
      expect(ContentNodeResource.list).toHaveBeenCalledWith({
        categories: ['test1'],
        max_results: 25,
        include_coach_content: false,
        exclude_modalities: Modalities.COURSE,
        exclude_course_ancestry: true,
      });
    });
    it('should set keywords when defined', () => {
      const { search } = prep({ keywords: `this is just a test` });
      ContentNodeResource.list.mockReturnValue(Promise.resolve({}));
      search();
      expect(ContentNodeResource.list).toHaveBeenCalledWith({
        question: `this is just a test`,
        max_results: 25,
        include_coach_content: false,
        exclude_modalities: Modalities.COURSE,
        exclude_course_ancestry: true,
      });
    });
    it('sends the interface language variant with base_languages', () => {
      const { search } = prep({ categories: 'test1' }, null, { base_languages: 'es' });
      ContentNodeResource.list.mockReturnValue(Promise.resolve({}));
      search();
      expect(ContentNodeResource.list).toHaveBeenCalledWith({
        base_languages: 'es',
        categories: ['test1'],
        max_results: 25,
        language_variant: 'es-419',
        include_coach_content: false,
        exclude_modalities: Modalities.COURSE,
        exclude_course_ancestry: true,
      });
    });
    it('sends no language variant on the labels-only request', () => {
      const { search } = prep({}, null, { base_languages: 'es' });
      ContentNodeResource.list.mockReturnValue(Promise.resolve({}));
      search();
      expect(ContentNodeResource.list).toHaveBeenCalledWith({
        base_languages: 'es',
        max_results: 1,
        include_coach_content: false,
        exclude_modalities: Modalities.COURSE,
        exclude_course_ancestry: true,
      });
    });
    it('sends the interface language variant to the progress fetch too', () => {
      useUser.mockImplementation(() => useUserMock({ isUserLoggedIn: true }));
      const fetchContentNodeProgress = jest.fn();
      const { search } = prep(
        { categories: 'test1' },
        null,
        { base_languages: 'es' },
        {
          fetchContentNodeProgress,
        },
      );
      search();
      expect(fetchContentNodeProgress).toHaveBeenCalledWith(
        expect.objectContaining({ language_variant: 'es-419' }),
      );
    });
    it('should set results, labels, and more with returned data', async () => {
      const { labels, more, results, search } = prep({ categories: 'test1,test2' });
      const expectedLabels = {
        available: ['labels'],
      };
      const expectedMore = {
        cursor: 'adalskdjsadlkjsadlkjsalkd',
      };
      const expectedResults = [{ id: 'node-id1' }];
      ContentNodeResource.list.mockReturnValue(
        Promise.resolve({
          labels: expectedLabels,
          results: expectedResults,
          more: expectedMore,
        }),
      );
      search();
      await nextTick();
      expect(get(labels)).toEqual(expectedLabels);
      expect(get(results)).toEqual(expectedResults);
      expect(get(more)).toEqual(expectedMore);
    });
  });
  describe('filters ref', () => {
    it('sends the filters on a scoped label request with no search terms', () => {
      const { search } = prep({}, null, ref({ base_languages: 'es' }));
      ContentNodeResource.list.mockClear();
      search();
      expect(ContentNodeResource.list).toHaveBeenCalledWith({
        max_results: 1,
        base_languages: 'es',
        include_coach_content: false,
        exclude_modalities: Modalities.COURSE,
        exclude_course_ancestry: true,
      });
    });

    it('sends nothing and clears labels when the filters are empty and there is no search', () => {
      const { search, labels } = prep({}, null, ref({}));
      set(labels, ['test']);
      ContentNodeResource.list.mockClear();
      search();
      expect(ContentNodeResource.list).not.toHaveBeenCalled();
      expect(get(labels)).toBeNull();
    });

    it('sends the current filters after they change', () => {
      const filters = ref({ base_languages: 'es' });
      const { search } = prep({ keywords: 'math' }, null, filters);
      set(filters, { base_languages: 'fr' });
      ContentNodeResource.list.mockClear();
      search();
      expect(ContentNodeResource.list).toHaveBeenCalledWith(
        expect.objectContaining({ question: 'math', max_results: 25, base_languages: 'fr' }),
      );
    });

    it('stops loading and clears labels when the scoped label request fails', async () => {
      const { search, labels, searchLoading } = prep({}, null, ref({ base_languages: 'es' }));
      await global.flushPromises();
      set(labels, ['test']);
      ContentNodeResource.list.mockRejectedValueOnce(new Error('device unreachable'));
      search();
      await global.flushPromises();
      expect(get(searchLoading)).toBe(false);
      expect(get(labels)).toBeNull();
    });

    it('stops loading and drops the previous results when the search request fails', async () => {
      const filters = ref({ base_languages: 'es' });
      ContentNodeResource.list.mockResolvedValue({
        results: [{ id: 'es1', content_id: 'es1' }],
        more: { cursor: 'c', base_languages: 'es' },
        labels: { categories: ['test'] },
      });
      const { search, searchLoading, results, more, labels } = prep(
        { keywords: 'math' },
        null,
        filters,
      );
      search();
      await global.flushPromises();
      expect(get(results)).toHaveLength(1);
      set(filters, { base_languages: 'fr' });
      ContentNodeResource.list.mockRejectedValueOnce(new Error('device unreachable'));
      search();
      await global.flushPromises();
      expect(get(searchLoading)).toBe(false);
      expect(get(results)).toEqual([]);
      expect(get(more)).toBeNull();
      expect(get(labels)).toBeNull();
    });
  });

  describe('searchLevel', () => {
    it('gives the level a search response reports', async () => {
      const { search, searchLevel } = prep({ keywords: 'fractions' });
      ContentNodeResource.list.mockResolvedValue({ search_level: 'lm' });
      search();
      await nextTick();
      expect(get(searchLevel)).toBe('lm');
    });

    it('defaults a search response with no level to keyword', async () => {
      const { search, searchLevel } = prep({ categories: 'test1' });
      ContentNodeResource.list.mockResolvedValue({});
      search();
      await nextTick();
      expect(get(searchLevel)).toBe('keyword');
    });

    it('is null while a replacement search loads', async () => {
      const { search, searchLevel, mockRoute } = prep({ keywords: 'fractions' });
      ContentNodeResource.list.mockResolvedValue({ search_level: 'lm' });
      search();
      await nextTick();
      expect(get(searchLevel)).toBe('lm');
      ContentNodeResource.list.mockReturnValue(new Promise(() => {}));
      mockRoute.query = { keywords: 'decimals' };
      await nextTick();
      expect(get(searchLevel)).toBeNull();
    });

    it.each([null, ref({ tree_id: 1, lft: 1, rght: 4 })])(
      'is null without a search (%p)',
      async descendant => {
        const { search, searchLevel } = prep({}, descendant);
        ContentNodeResource.list.mockResolvedValue({ search_level: 'keyword' });
        search();
        await nextTick();
        expect(get(searchLevel)).toBeNull();
      },
    );

    it('is null once the search is cleared', async () => {
      const { search, searchLevel, mockRoute } = prep({ keywords: 'fractions' });
      ContentNodeResource.list.mockResolvedValue({ search_level: 'lm' });
      search();
      await nextTick();
      mockRoute.query = {};
      await nextTick();
      expect(get(searchLevel)).toBeNull();
    });
  });

  describe('responses to a replaced search', () => {
    it('discards an older search response that resolves after a newer search starts', async () => {
      const { search, searchLevel, results, searchLoading, mockRoute } = prep({
        keywords: 'fractions',
      });
      const older = pendingResponse();
      const newer = pendingResponse();
      ContentNodeResource.list.mockReturnValueOnce(older.promise);
      search();
      ContentNodeResource.list.mockReturnValueOnce(newer.promise);
      mockRoute.query = { keywords: 'decimals' };
      await nextTick();
      older.resolve({ results: [{ id: 'fractions' }], search_level: 'lm', labels: {} });
      await nextTick();
      expect(get(searchLevel)).toBeNull();
      expect(get(results)).toEqual([]);
      expect(get(searchLoading)).toBe(true);
      newer.resolve({ results: [{ id: 'decimals' }], search_level: 'vector', labels: {} });
      await nextTick();
      expect(get(searchLevel)).toBe('vector');
      expect(get(results)).toEqual([{ id: 'decimals' }]);
    });

    it('discards a search response that resolves after the search is cleared', async () => {
      const { search, searchLevel, results, searchLoading, mockRoute } = prep({
        keywords: 'fractions',
      });
      const older = pendingResponse();
      ContentNodeResource.list.mockReturnValueOnce(older.promise);
      search();
      mockRoute.query = {};
      await nextTick();
      older.resolve({ results: [{ id: 'fractions' }], search_level: 'lm', labels: {} });
      await nextTick();
      expect(get(searchLevel)).toBeNull();
      expect(get(results)).toEqual([]);
      expect(get(searchLoading)).toBe(false);
    });

    it('discards an older labels response that resolves after a newer one', async () => {
      const descendant = ref({ tree_id: 1, lft: 1, rght: 4 });
      const { search, labels } = prep({}, descendant);
      const older = pendingResponse();
      const newer = pendingResponse();
      const newerLabels = { available: ['newer'] };
      ContentNodeResource.list.mockReturnValueOnce(older.promise);
      search();
      ContentNodeResource.list.mockReturnValueOnce(newer.promise);
      search();
      newer.resolve({ labels: newerLabels });
      await nextTick();
      older.resolve({ labels: { available: ['older'] } });
      await nextTick();
      expect(get(labels)).toEqual(newerLabels);
    });

    it('discards a page of more results that resolves after a newer search starts', async () => {
      const { search, searchMore, results, more, moreLoading, mockRoute } = prep({
        keywords: 'fractions',
      });
      ContentNodeResource.list.mockResolvedValueOnce({
        results: [{ id: 'fractions1', content_id: 'fractions1' }],
        more: { cursor: 'fractions' },
        labels: {},
      });
      search();
      await nextTick();
      const morePage = pendingResponse();
      ContentNodeResource.list.mockReturnValueOnce(morePage.promise);
      searchMore();
      const newerResults = [{ id: 'decimals1', content_id: 'decimals1' }];
      ContentNodeResource.list.mockResolvedValueOnce({
        results: newerResults,
        more: null,
        labels: {},
      });
      mockRoute.query = { keywords: 'decimals' };
      await nextTick();
      morePage.resolve({
        results: [{ id: 'fractions2', content_id: 'fractions2' }],
        more: { cursor: 'fractions2' },
        labels: {},
      });
      await nextTick();
      expect(get(results)).toEqual(newerResults);
      expect(get(more)).toBeNull();
      expect(get(moreLoading)).toBe(false);
    });

    it('keeps loading the newer search when a replaced page of more results fails', async () => {
      const { search, searchMore, searchLoading, mockRoute } = prep(
        { keywords: 'fractions' },
        null,
        ref({ base_languages: 'es' }),
      );
      ContentNodeResource.list.mockResolvedValueOnce({
        results: [{ id: 'fractions1', content_id: 'fractions1' }],
        more: { cursor: 'fractions' },
        labels: {},
      });
      search();
      await nextTick();
      const morePage = pendingResponse();
      ContentNodeResource.list.mockReturnValueOnce(morePage.promise);
      searchMore();
      ContentNodeResource.list.mockReturnValueOnce(pendingResponse().promise);
      mockRoute.query = {};
      await nextTick();
      morePage.reject(new Error('device unreachable'));
      await global.flushPromises();
      expect(get(searchLoading)).toBe(true);
    });

    it('lets the newer search load more while a replaced page is still pending', async () => {
      const { search, searchMore, results, moreLoading, mockRoute } = prep({
        keywords: 'fractions',
      });
      ContentNodeResource.list.mockResolvedValueOnce({
        results: [{ id: 'fractions1', content_id: 'fractions1' }],
        more: { cursor: 'fractions' },
        labels: {},
      });
      search();
      await nextTick();
      const stalePage = pendingResponse();
      ContentNodeResource.list.mockReturnValueOnce(stalePage.promise);
      searchMore();
      const decimals1 = { id: 'decimals1', content_id: 'decimals1' };
      ContentNodeResource.list.mockResolvedValueOnce({
        results: [decimals1],
        more: { cursor: 'decimals' },
        labels: {},
      });
      mockRoute.query = { keywords: 'decimals' };
      await nextTick();
      await nextTick();
      expect(get(moreLoading)).toBe(false);
      const newerPage = pendingResponse();
      ContentNodeResource.list.mockReturnValueOnce(newerPage.promise);
      searchMore();
      expect(ContentNodeResource.list).toHaveBeenLastCalledWith({ cursor: 'decimals' });
      stalePage.resolve({ results: [], more: null, labels: {} });
      await nextTick();
      expect(get(moreLoading)).toBe(true);
      const decimals2 = { id: 'decimals2', content_id: 'decimals2' };
      newerPage.resolve({ results: [decimals2], more: null, labels: {} });
      await nextTick();
      expect(get(results)).toEqual([decimals1, decimals2]);
      expect(get(moreLoading)).toBe(false);
    });

    it('keeps the newer search results when an older search request fails', async () => {
      const filters = ref({ base_languages: 'es' });
      const { search, results, more, labels } = prep({ keywords: 'math' }, null, filters);
      const older = pendingResponse();
      ContentNodeResource.list.mockReturnValueOnce(older.promise);
      search();
      const newerResponse = {
        results: [{ id: 'fr1', content_id: 'fr1' }],
        more: { cursor: 'fr' },
        labels: { available: ['fr'] },
      };
      ContentNodeResource.list.mockResolvedValueOnce(newerResponse);
      set(filters, { base_languages: 'fr' });
      search();
      await global.flushPromises();
      older.reject(new Error('device unreachable'));
      await global.flushPromises();
      expect(get(results)).toEqual(newerResponse.results);
      expect(get(more)).toEqual(newerResponse.more);
      expect(get(labels)).toEqual(newerResponse.labels);
    });

    it('keeps the newer labels when an older labels request fails', async () => {
      const filters = ref({ base_languages: 'es' });
      const { search, labels } = prep({}, null, filters);
      const older = pendingResponse();
      ContentNodeResource.list.mockReturnValueOnce(older.promise);
      search();
      const newerLabels = { available: ['fr'] };
      ContentNodeResource.list.mockResolvedValueOnce({ labels: newerLabels });
      set(filters, { base_languages: 'fr' });
      search();
      await global.flushPromises();
      older.reject(new Error('device unreachable'));
      await global.flushPromises();
      expect(get(labels)).toEqual(newerLabels);
    });
  });

  describe('searchMore method', () => {
    it('should not call anything when not displaying search terms', () => {
      const { searchMore } = prep();
      ContentNodeResource.list.mockClear();
      ContentNodeResource.list.mockReturnValue(Promise.resolve({}));
      searchMore();
      expect(ContentNodeResource.list).not.toHaveBeenCalled();
    });
    it('should not call anything when more is null', () => {
      const { more, searchMore } = prep({ categories: 'test1' });
      ContentNodeResource.list.mockClear();
      ContentNodeResource.list.mockReturnValue(Promise.resolve({}));
      set(more, null);
      searchMore();
      expect(ContentNodeResource.list).not.toHaveBeenCalled();
    });
    it('should not call anything when moreLoading is true', () => {
      const { more, moreLoading, searchMore } = prep({ categories: 'test1' });
      ContentNodeResource.list.mockClear();
      ContentNodeResource.list.mockReturnValue(Promise.resolve({}));
      set(more, {});
      set(moreLoading, true);
      searchMore();
      expect(ContentNodeResource.list).not.toHaveBeenCalled();
    });
    it('should pass the more object directly as the query parameters', () => {
      const { more, searchMore } = prep({ categories: 'test1,test2,test3' });
      ContentNodeResource.list.mockReturnValue(Promise.resolve({}));
      const moreExpected = { test: 'this', not: 'that' };
      set(more, moreExpected);
      searchMore();
      expect(ContentNodeResource.list).toHaveBeenCalledWith(moreExpected);
    });
    it('should set results, more and labels', async () => {
      const { labels, more, results, searchMore, search } = prep({
        categories: 'test1,test2,test3',
      });
      const expectedLabels = {
        available: ['labels'],
      };
      const expectedMore = {
        cursor: 'adalskdjsadlkjsadlkjsalkd',
      };
      const originalResults = [{ id: 'originalId', content_id: 'first' }];
      ContentNodeResource.list.mockReturnValue(
        Promise.resolve({
          labels: expectedLabels,
          results: originalResults,
          more: expectedMore,
        }),
      );
      search();
      await nextTick();
      const expectedResults = [{ id: 'node-id1', content_id: 'second' }];
      ContentNodeResource.list.mockReturnValue(
        Promise.resolve({
          labels: expectedLabels,
          results: expectedResults,
          more: expectedMore,
        }),
      );
      set(more, {});
      searchMore();
      await nextTick();
      expect(get(labels)).toEqual(expectedLabels);
      expect(get(results)).toEqual(originalResults.concat(expectedResults));
      expect(get(more)).toEqual(expectedMore);
    });
    it('stops loading and keeps the loaded results when the request fails', async () => {
      const { results, searchMore, search, searchLoading, moreLoading } = prep(
        { keywords: 'x' },
        null,
        ref({ base_languages: 'es' }),
      );
      const originalResults = [{ id: 'originalId', content_id: 'first' }];
      ContentNodeResource.list.mockResolvedValueOnce({
        labels: {},
        results: originalResults,
        more: { cursor: 'c' },
      });
      search();
      await global.flushPromises();
      ContentNodeResource.list.mockRejectedValueOnce(new Error('device unreachable'));
      searchMore();
      await global.flushPromises();
      expect(get(moreLoading)).toBe(false);
      expect(get(searchLoading)).toBe(false);
      expect(get(results)).toEqual(originalResults);
    });
  });
  describe('removeFilterTag method', () => {
    it('should remove a filter from the searchTerms', () => {
      const { removeFilterTag, router } = prep({
        categories: 'test1,test2',
      });
      removeFilterTag({ value: 'test1', key: 'categories' });
      expect(router.push).toHaveBeenCalledWith({
        name,
        query: {
          categories: 'test2',
        },
      });
    });
    it('should remove keywords from the searchTerms', () => {
      const { removeFilterTag, router } = prep({
        keywords: 'test',
      });
      removeFilterTag({ value: 'test', key: 'keywords' });
      expect(router.push).toHaveBeenCalledWith({
        name,
        query: {},
      });
    });
    it('should not remove any other filters', () => {
      const { removeFilterTag, router } = prep({
        categories: 'test1,test2',
        learning_activities: 'watch',
      });
      removeFilterTag({ value: 'test1', key: 'categories' });
      expect(router.push).toHaveBeenCalledWith({
        name,
        query: {
          categories: 'test2',
          learning_activities: 'watch',
        },
      });
    });
  });
  describe('clearSearch method', () => {
    it('should remove all filters from the searchTerms', () => {
      const { clearSearch, router } = prep({
        categories: 'test1,test2',
        learning_activities: 'watch',
        keywords: 'this',
      });
      clearSearch();
      expect(router.push).toHaveBeenCalledWith({
        name,
        query: {},
      });
    });
  });

  describe('selectFilterCombination', () => {
    it('applies every filter and strips all matched words', async () => {
      ContentNodeResource.list.mockReturnValue(Promise.resolve({ results: [], labels: {} }));
      const api = mountSearch().getApi();
      api.setKeywords('watch math');
      await nextTick();
      ContentNodeResource.list.mockClear();
      api.selectFilterCombination([
        {
          filterKey: 'learning_activities',
          filterValue: 'WATCHVAL',
          label: 'Watch',
          type: 'activity',
          key: 'WATCH',
        },
        { filterKey: 'categories', filterValue: 'MATHVAL', label: 'Mathematics', type: 'category' },
      ]);
      await nextTick();
      await nextTick();
      const calls = ContentNodeResource.list.mock.calls.filter(c => c[0]?.max_results === 25);
      const params = calls[calls.length - 1][0];
      expect(params.learning_activities).toEqual(['WATCHVAL']);
      expect(params.categories).toEqual(['MATHVAL']);
      expect(params.question).toBeUndefined();
    });
  });

  describe('global labels', () => {
    const remoteBaseurl = 'https://remote.example.org/';

    // The device's baseurl resolves asynchronously, so the setup-time fetch of the
    // label catalog goes out before it is known and races the one the baseurl
    // watcher starts. Drive both by hand to pin down which response wins.
    function mountWithBaseurl(baseurl) {
      const mockRoute = Vue.observable({ query: {}, name });
      useRoute.mockReturnValue(mockRoute);
      useRouter.mockReturnValue({ push: jest.fn().mockReturnValue(Promise.resolve()) });
      let api = null;
      const Child = defineComponent({
        setup() {
          api = injectBaseSearch();
          return () => h('div');
        },
      });
      const Parent = defineComponent({
        setup() {
          useBaseSearch({ baseurl });
          return () => h(Child);
        },
      });
      const utils = render(Parent);
      return { getApi: () => api, ...utils };
    }

    it('discards a label response for a baseurl that is no longer current', async () => {
      const resolvers = {};
      ContentNodeResource.list = jest.fn(
        params =>
          new Promise(resolve => {
            resolvers[params.baseurl || 'local'] = resolve;
          }),
      );
      const baseurl = ref(undefined);
      const { getApi } = mountWithBaseurl(baseurl);

      // Fetched at setup, before the device is known, so this is the local catalog.
      expect(Object.keys(resolvers)).toEqual(['local']);

      set(baseurl, remoteBaseurl);
      await nextTick();
      expect(Object.keys(resolvers)).toEqual(['local', remoteBaseurl]);

      // The device's labels arrive first...
      resolvers[remoteBaseurl]({ labels: { learning_activities: [LearningActivities.CREATE] } });
      await global.flushPromises();
      // ...then the local ones land late and must not replace them.
      resolvers.local({ labels: { learning_activities: [LearningActivities.WATCH] } });
      await global.flushPromises();

      expect(get(getApi().availableLearningActivities)).toEqual({
        CREATE: LearningActivities.CREATE,
      });
    });

    it("does not leave another device's labels on display when the fetch fails", async () => {
      let rejectRemote;
      ContentNodeResource.list = jest.fn(params =>
        params.baseurl
          ? new Promise((resolve, reject) => {
              rejectRemote = reject;
            })
          : Promise.resolve({ labels: { learning_activities: [LearningActivities.WATCH] } }),
      );
      const baseurl = ref(undefined);
      const { getApi } = mountWithBaseurl(baseurl);
      await global.flushPromises();
      expect(get(getApi().availableLearningActivities)).toEqual({
        WATCH: LearningActivities.WATCH,
      });

      set(baseurl, remoteBaseurl);
      await nextTick();
      rejectRemote(new Error('device unreachable'));
      await global.flushPromises();

      expect(get(getApi().availableLearningActivities)).toEqual({});
    });
  });

  describe('keyword autocomplete', () => {
    beforeEach(() => {
      jest.useFakeTimers();
    });
    afterEach(() => {
      jest.useRealTimers();
    });

    it('sends the filters on an autocomplete request', () => {
      const api = mountSearch({ filters: ref({ base_languages: 'es' }) }).getApi();
      ContentNodeResource.list.mockClear();
      api.keyWordAutoCompleteHandler('math');
      jest.advanceTimersByTime(300);
      expect(ContentNodeResource.list).toHaveBeenCalledWith(
        expect.objectContaining({ search: 'math', max_results: 3, base_languages: 'es' }),
      );
    });

    it('discards a slower, older autocomplete response that resolves after a newer one', async () => {
      const api = mountSearch().getApi();
      const resolvers = [];
      ContentNodeResource.list.mockImplementation(
        () => new Promise(resolve => resolvers.push(resolve)),
      );

      api.keyWordAutoCompleteHandler('first query');
      jest.advanceTimersByTime(300);
      api.keyWordAutoCompleteHandler('second query');
      jest.advanceTimersByTime(300);
      expect(resolvers).toHaveLength(2);

      // Newer request resolves first...
      resolvers[1]({ results: [{ id: 'second-result' }] });
      await Promise.resolve();
      await Promise.resolve();
      // ...then the stale older request resolves late and must not clobber it.
      resolvers[0]({ results: [{ id: 'first-result' }] });
      await Promise.resolve();
      await Promise.resolve();

      expect(get(api.autoCompleteSuggestions).map(s => s.id)).toEqual(['second-result']);
    });

    it('suggests no language for a language name in the label catalog', async () => {
      ContentNodeResource.list.mockResolvedValue({
        labels: { languages: [{ id: 'es', lang_name: 'Español' }] },
      });
      const api = mountSearch().getApi();
      await Promise.resolve();
      await Promise.resolve();

      api.keyWordAutoCompleteHandler('Español');

      expect(get(api.autoCompleteSuggestions)).toEqual([]);
    });

    it.each([
      [{ base_languages: 'es' }, { base_languages: 'es', language_variant: 'es-419' }],
      [{}, {}],
    ])('sends the language variant only with base_languages %o', (filters, expected) => {
      const api = mountSearch({ filters }).getApi();
      ContentNodeResource.list.mockClear();
      ContentNodeResource.list.mockResolvedValue({ results: [] });
      api.keyWordAutoCompleteHandler('fraction');
      jest.advanceTimersByTime(300);
      expect(ContentNodeResource.list).toHaveBeenCalledWith({
        ...expected,
        search: 'fraction',
        max_results: 3,
        kind: 'content',
        include_coach_content: false,
        exclude_modalities: Modalities.COURSE,
        exclude_course_ancestry: true,
      });
    });

    it('cancels the pending debounced fetch on unmount', () => {
      const { getApi, unmount } = mountSearch();
      ContentNodeResource.list.mockClear();
      getApi().keyWordAutoCompleteHandler('fraction');
      unmount();
      jest.advanceTimersByTime(300);
      expect(ContentNodeResource.list).not.toHaveBeenCalled();
    });
  });

  describe('appliedFilters', () => {
    it('lists no language from the URL', () => {
      const api = mountSearch({}, { languages: 'es', categories: 'x' }).getApi();
      expect(api.appliedFilters()).toEqual([{ key: 'categories', value: 'x' }]);
    });
  });

  describe('labelForFilter', () => {
    const { basicSkills$, mathematics$, watch$ } = coreStrings;

    it('returns a keyword as typed', () => {
      const api = mountSearch().getApi();
      expect(api.labelForFilter('keywords', 'hummingbirds')).toBe('hummingbirds');
    });

    it('translates a learning activity', () => {
      const api = mountSearch().getApi();
      expect(api.labelForFilter('learning_activities', LearningActivities.WATCH)).toBe(watch$());
    });

    it('translates a nested subcategory, not its raw path', () => {
      const api = mountSearch().getApi();
      expect(api.labelForFilter('categories', Categories.MATHEMATICS)).toBe(mathematics$());
    });

    it('translates a grade level', () => {
      const api = mountSearch().getApi();
      expect(api.labelForFilter('grade_levels', 'basic_skills')).toBe(basicSkills$());
    });
  });

  describe('with searchLanguages', () => {
    const options = { searchLanguages: true };
    const spanish = { id: 'es', lang_name: 'Español' };

    it('reads languages from the URL', () => {
      const { searchTerms } = prep({ languages: 'es,fr' }, null, null, options);
      expect(get(searchTerms).languages).toEqual({ es: true, fr: true });
    });

    it('writes languages to the URL', () => {
      const { searchTerms, router } = prep({}, null, null, options);
      set(searchTerms, { languages: { es: true } });
      expect(router.push).toHaveBeenCalledWith({ name, query: { languages: 'es' } });
    });

    it('sends languages from the URL on search', () => {
      const { search } = prep({ languages: 'es' }, null, null, options);
      search();
      expect(ContentNodeResource.list).toHaveBeenCalledWith({
        languages: ['es'],
        max_results: 25,
        include_coach_content: false,
        exclude_modalities: Modalities.COURSE,
        exclude_course_ancestry: true,
      });
    });

    it('displays search results when the only value is for languages', () => {
      const { displayingSearchResults } = prep({ languages: 'es' }, null, null, options);
      expect(get(displayingSearchResults)).toBe(true);
    });

    it('keeps searchable language labels as ids', async () => {
      const { labels, search } = prep({ languages: 'es' }, null, null, options);
      ContentNodeResource.list.mockReturnValue(
        Promise.resolve({ labels: { categories: [], languages: [spanish] } }),
      );
      search();
      await nextTick();
      expect(get(labels)).toEqual({ categories: [], languages: ['es'] });
    });

    it('lists a language from the URL in appliedFilters', () => {
      const api = mountSearch(options, { languages: 'es', categories: 'x' }).getApi();
      expect(api.appliedFilters()).toEqual([
        { key: 'categories', value: 'x' },
        { key: 'languages', value: 'es' },
      ]);
    });

    it('provides the catalog languages', async () => {
      ContentNodeResource.list.mockReturnValue(
        Promise.resolve({ labels: { languages: [spanish] } }),
      );
      const api = mountSearch(options).getApi();
      await nextTick();
      await nextTick();
      expect(get(api.availableLanguages)).toEqual([spanish]);
    });

    it('provides no languages to a caller without it', async () => {
      ContentNodeResource.list.mockReturnValue(
        Promise.resolve({ labels: { languages: [spanish] } }),
      );
      const api = mountSearch().getApi();
      await nextTick();
      await nextTick();
      expect(get(api.availableLanguages)).toEqual([]);
    });

    it('names a language from the label catalog, not its code', async () => {
      ContentNodeResource.list.mockReturnValue(
        Promise.resolve({ labels: { languages: [spanish] } }),
      );
      const api = mountSearch(options).getApi();
      await nextTick();
      await nextTick();
      expect(api.labelForFilter('languages', spanish.id)).toBe(spanish.lang_name);
    });

    it('falls back to the code for a language missing from the catalog', () => {
      const api = mountSearch(options).getApi();
      expect(api.labelForFilter('languages', 'xx')).toBe('xx');
    });
  });

  describe('screen reader announcements', () => {
    const { filterToggledResultsCount$, filterToggledMoreThanResultsCount$ } =
      searchAndFilterStrings;

    beforeEach(() => {
      mockSendPoliteMessage.mockClear();
    });

    it('announces the result count and the keyword itself', async () => {
      ContentNodeResource.list.mockReturnValue(
        Promise.resolve({
          results: [
            { id: '1', content_id: 'a' },
            { id: '2', content_id: 'b' },
          ],
          labels: {},
        }),
      );
      const api = mountSearch({ announceResults: true }).getApi();

      api.setKeywords('math');
      await nextTick();
      await nextTick();

      expect(mockSendPoliteMessage).toHaveBeenCalledWith(
        filterToggledResultsCount$({ count: 2, filterLabels: 'math' }),
      );
    });

    it('announces the result count and active filter labels', async () => {
      ContentNodeResource.list.mockReturnValue(
        Promise.resolve({ results: [{ id: '1' }], labels: {} }),
      );
      const api = mountSearch({ announceResults: true }).getApi();

      api.toggleFilter({ key: 'learning_activities', value: LearningActivities.WATCH });
      await nextTick();
      await nextTick();

      expect(mockSendPoliteMessage).toHaveBeenCalledWith(
        filterToggledResultsCount$({ count: 1, filterLabels: 'Watch' }),
      );
    });

    it('announces "more than" the count when more results are available than were fetched', async () => {
      ContentNodeResource.list.mockReturnValue(
        Promise.resolve({ results: [{ id: '1' }], more: { cursor: 'next' }, labels: {} }),
      );
      const api = mountSearch({ announceResults: true }).getApi();

      api.setKeywords('math');
      await nextTick();
      await nextTick();

      expect(mockSendPoliteMessage).toHaveBeenCalledWith(
        filterToggledMoreThanResultsCount$({ count: 1, filterLabels: 'math' }),
      );
    });

    it('words an uncounted total the same way as the visible results heading', async () => {
      ContentNodeResource.list.mockReturnValue(
        Promise.resolve({ results: [{ id: '1' }], more: { cursor: 'next' }, labels: {} }),
      );
      const api = mountSearch({ announceResults: true }).getApi();

      api.setKeywords('math');
      await nextTick();
      await nextTick();

      // SearchResultsGrid shows uncountedAdditionalResults when `more` is set
      const [[announcement]] = mockSendPoliteMessage.mock.calls;
      expect(announcement).toContain(coreString('uncountedAdditionalResults', { num: 1 }));
    });

    it('does not announce unless the caller opts in', async () => {
      ContentNodeResource.list.mockReturnValue(
        Promise.resolve({ results: [{ id: '1' }], labels: {} }),
      );
      const api = mountSearch().getApi();

      api.setKeywords('math');
      await nextTick();
      await nextTick();

      expect(mockSendPoliteMessage).not.toHaveBeenCalled();
    });

    it('does not announce anything once clearing back to no search at all', async () => {
      ContentNodeResource.list.mockReturnValue(
        Promise.resolve({ results: [{ id: '1' }], labels: {} }),
      );
      const api = mountSearch({ announceResults: true }).getApi();

      api.setKeywords('math');
      await nextTick();
      await nextTick();
      mockSendPoliteMessage.mockClear();

      api.clearSearch();
      await nextTick();
      await nextTick();

      expect(mockSendPoliteMessage).not.toHaveBeenCalled();
    });
  });
});
