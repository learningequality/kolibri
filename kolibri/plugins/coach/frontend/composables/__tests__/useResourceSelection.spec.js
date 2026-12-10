import Vue, { defineComponent, h } from 'vue';
import { render } from '@testing-library/vue';
import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
import ChannelResource from 'kolibri-common/apiResources/ChannelResource';
import useUser, { useUserMock } from 'kolibri/composables/useUser'; // eslint-disable-line
import { useRoute, useRouter } from 'vue-router/composables'; // eslint-disable-line
import useResourceSelection from '../useResourceSelection';

jest.mock('kolibri/composables/useUser');
jest.mock('vue-router/composables', () => ({
  useRoute: jest.fn(),
  useRouter: jest.fn(),
}));

const labels = {
  learning_activities: [],
  categories: [],
  learner_needs: [],
  grade_levels: [],
  accessibility_labels: [],
  languages: [],
};

function deferred() {
  let resolve;
  const promise = new Promise(r => (resolve = r));
  return { promise, resolve };
}

function treeFor(id) {
  return { id, tree_id: `tree-${id}`, lft: 1, rght: 10, children: { results: [{ id: 'child' }] } };
}

const isSearchRequest = params => params.max_results === 25;

function searchRequests() {
  return ContentNodeResource.list.mock.calls.map(([params]) => params).filter(isSearchRequest);
}

function setup({ query = {}, options = {} } = {}) {
  const route = Vue.observable({ query });
  const router = { push: jest.fn(() => Promise.resolve()) };
  useRoute.mockReturnValue(route);
  useRouter.mockReturnValue(router);
  let api;
  render(
    defineComponent({
      setup() {
        api = useResourceSelection(options);
        return () => h('div');
      },
    }),
  );
  return { api, route, router };
}

describe('useResourceSelection', () => {
  beforeEach(() => {
    useUser.mockImplementation(() => useUserMock());
    ContentNodeResource.list = jest.fn(() => Promise.resolve({ results: [], labels }));
    ContentNodeResource.fetchBookmarks = jest.fn(() => Promise.resolve({ results: [] }));
    ContentNodeResource.fetchTree = jest.fn(({ id }) => Promise.resolve(treeFor(id)));
    ChannelResource.list = jest.fn(() => Promise.resolve([]));
  });

  describe('first load', () => {
    it('fetches bookmarks and channels', () => {
      setup();
      expect(ContentNodeResource.fetchBookmarks).toHaveBeenCalledTimes(1);
      expect(ChannelResource.list).toHaveBeenCalledTimes(1);
    });

    it('does not fetch the topic tree without a topicId', () => {
      setup();
      expect(ContentNodeResource.fetchTree).not.toHaveBeenCalled();
    });

    it('does not search when the URL has no search terms', async () => {
      setup({ options: { search: { filters: { kind: 'exercise' } } } });
      await global.flushPromises();
      const listParams = ContentNodeResource.list.mock.calls.map(([params]) => params);
      expect(listParams).not.toContainEqual(expect.objectContaining({ kind: 'exercise' }));
    });

    it('searches when the URL has search terms', async () => {
      setup({ query: { categories: 'c1' } });
      await global.flushPromises();
      expect(searchRequests()).toEqual([expect.objectContaining({ categories: ['c1'] })]);
    });
  });

  describe('fetch options', () => {
    it('sends the channels filters and applies their annotator', async () => {
      const channel = { id: 'ch1' };
      ChannelResource.list = jest.fn(() => Promise.resolve([channel]));
      const annotator = jest.fn(results => results.map(c => ({ ...c, annotated: true })));
      const { api } = setup({
        options: { channels: { filters: { has_exercise: true }, annotator } },
      });
      await global.flushPromises();
      expect(ChannelResource.list).toHaveBeenCalledWith({ available: true, has_exercise: true });
      expect(annotator).toHaveBeenCalledWith([channel]);
      expect(api.channelsFetch.data.value).toEqual([{ id: 'ch1', annotated: true }]);
    });

    it('sends the bookmarks filters and applies their annotator', async () => {
      const bookmark = { id: 'b1' };
      ContentNodeResource.fetchBookmarks = jest.fn(() => Promise.resolve({ results: [bookmark] }));
      const annotator = jest.fn(results => results.map(b => ({ ...b, annotated: true })));
      const { api } = setup({
        options: { bookmarks: { filters: { kind: 'exercise' }, annotator } },
      });
      await global.flushPromises();
      expect(ContentNodeResource.fetchBookmarks).toHaveBeenCalledWith({
        params: { limit: 25, available: true, kind: 'exercise' },
      });
      expect(annotator).toHaveBeenCalledWith([bookmark]);
      expect(api.bookmarksFetch.data.value).toEqual([{ id: 'b1', annotated: true }]);
      expect(api.bookmarksFetch.count.value).toBe(1);
    });

    it('sends the topicTree filters and applies their annotator', async () => {
      const annotator = jest.fn(results => results.map(r => ({ ...r, annotated: true })));
      const { api } = setup({
        query: { topicId: 't1' },
        options: { topicTree: { filters: { kind_in: ['exercise'] }, annotator } },
      });
      await global.flushPromises();
      expect(ContentNodeResource.fetchTree).toHaveBeenCalledWith({
        id: 't1',
        params: { include_coach_content: true, kind_in: ['exercise'] },
      });
      expect(annotator).toHaveBeenCalledWith([{ id: 'child' }]);
      expect(api.treeFetch.data.value).toEqual([{ id: 'child', annotated: true }]);
    });
  });

  describe('topic', () => {
    it('fetches the tree again when topicId changes', async () => {
      const { api, route } = setup({ query: { topicId: 't1' } });
      await global.flushPromises();
      route.query = { topicId: 't2' };
      await global.flushPromises();
      expect(ContentNodeResource.fetchTree).toHaveBeenLastCalledWith({
        id: 't2',
        params: { include_coach_content: true },
      });
      expect(api.topic.value).toEqual(treeFor('t2'));
    });

    it('is reset when topicId is removed', async () => {
      const { api, route } = setup({ query: { topicId: 't1' } });
      await global.flushPromises();
      route.query = {};
      await global.flushPromises();
      expect(api.topic.value).toBeNull();
    });
  });

  describe('searchFetch.fetchData', () => {
    it('waits for the topic before searching within it', async () => {
      const tree = deferred();
      ContentNodeResource.fetchTree = jest.fn(() => tree.promise);
      setup({ query: { topicId: 't1', categories: 'c1' } });
      await global.flushPromises();
      expect(searchRequests()).toEqual([]);

      tree.resolve(treeFor('t1'));
      await global.flushPromises();
      expect(searchRequests()).toEqual([
        expect.objectContaining({ categories: ['c1'], tree_id: 'tree-t1' }),
      ]);
    });

    it('searches once the searchTopicId topic loads', async () => {
      const { route } = setup({
        query: { topicId: 't1', searchTopicId: 't2', searchResultTopicId: 't1', categories: 'c1' },
      });
      await global.flushPromises();
      route.query = { ...route.query, topicId: 't2' };
      await global.flushPromises();
      expect(searchRequests()).toEqual([
        expect.objectContaining({ categories: ['c1'], tree_id: 'tree-t2' }),
      ]);
    });

    it('sends the search filters', async () => {
      const { api } = setup({
        query: { categories: 'c1' },
        options: { search: { filters: { kind: 'exercise' } } },
      });
      await global.flushPromises();
      ContentNodeResource.list.mockClear();
      await api.searchFetch.fetchData();
      expect(searchRequests()).toEqual([expect.objectContaining({ kind: 'exercise' })]);
    });

    it('sends languages from the URL on search', async () => {
      const { api } = setup({ query: { languages: 'es' } });
      await global.flushPromises();
      ContentNodeResource.list.mockClear();
      await api.searchFetch.fetchData();
      expect(searchRequests()).toEqual([expect.objectContaining({ languages: ['es'] })]);
    });
  });

  describe('loading', () => {
    it.each([
      ['bookmarks', () => ContentNodeResource, 'fetchBookmarks', {}],
      ['channels', () => ChannelResource, 'list', {}],
      ['topic tree', () => ContentNodeResource, 'fetchTree', { topicId: 't1' }],
    ])('is true while %s are loading', async (_, resource, method, query) => {
      const pending = deferred();
      const original = resource()[method];
      resource()[method] = jest.fn(() => pending.promise);
      const { api } = setup({ query });
      await global.flushPromises();
      expect(api.loading.value).toBe(true);

      pending.resolve(await original({ id: 't1' }));
      await global.flushPromises();
      expect(api.loading.value).toBe(false);
    });

    it('is true while search is loading', async () => {
      const pending = deferred();
      ContentNodeResource.list = jest.fn(params =>
        isSearchRequest(params) ? pending.promise : Promise.resolve({ labels }),
      );
      const { api } = setup({ query: { categories: 'c1' } });
      await global.flushPromises();
      expect(api.loading.value).toBe(true);

      pending.resolve({ results: [], labels });
      await global.flushPromises();
      expect(api.loading.value).toBe(false);
    });
  });

  describe('selection', () => {
    const a = { id: 'a' };
    const b = { id: 'b' };
    const c = { id: 'c' };

    it('selects one resource', () => {
      const { api } = setup();
      api.selectResources([a]);
      expect(api.selectedResources.value).toEqual([a]);
    });

    it('selects several resources', () => {
      const { api } = setup();
      api.selectResources([a, b]);
      expect(api.selectedResources.value).toEqual([a, b]);
    });

    it('does not select a resource twice', () => {
      const { api } = setup();
      api.selectResources([a]);
      api.selectResources([a]);
      expect(api.selectedResources.value).toEqual([a]);
      api.selectResources([a, b]);
      expect(api.selectedResources.value).toEqual([a, b]);
    });

    it('leaves the selection unchanged for an empty list', () => {
      const { api } = setup();
      api.selectResources([a]);
      api.selectResources([]);
      expect(api.selectedResources.value).toEqual([a]);
    });

    it('deselects resources', () => {
      const { api } = setup();
      api.selectResources([a, b, c]);
      api.deselectResources([a, c]);
      expect(api.selectedResources.value).toEqual([b]);
    });

    it('replaces the selection', () => {
      const { api } = setup();
      api.selectResources([a]);
      api.setSelectedResources([b, c]);
      expect(api.selectedResources.value).toEqual([b, c]);
    });
  });

  describe('search terms', () => {
    it('clearSearch removes every search term from the URL', () => {
      const { api, router } = setup({ query: { topicId: 't1', categories: 'c1', keywords: 'x' } });
      api.clearSearch();
      expect(router.push).toHaveBeenCalledWith(
        expect.objectContaining({ query: { topicId: 't1' } }),
      );
    });

    it('removeSearchFilterTag removes that value from the URL', () => {
      const { api, router } = setup({ query: { categories: 'c1,c2' } });
      api.removeSearchFilterTag({ key: 'categories', value: 'c1' });
      expect(router.push).toHaveBeenCalledWith(
        expect.objectContaining({ query: { categories: 'c2' } }),
      );
    });

    it('passes searchResultsRouteName to the pushed route', () => {
      const { api, router } = setup({
        query: { categories: 'c1' },
        options: { searchResultsRouteName: 'SEARCH_RESULTS' },
      });
      api.removeSearchFilterTag({ key: 'categories', value: 'c1' });
      expect(router.push).toHaveBeenCalledWith(
        expect.objectContaining({ name: 'SEARCH_RESULTS', query: {} }),
      );
    });
  });
});
