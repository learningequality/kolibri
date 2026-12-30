import VueRouter from 'vue-router';
import { ref, watch } from 'vue';

import { render, screen, within } from '@testing-library/vue';
import userEvent from '@testing-library/user-event';
import { handleApiError } from 'kolibri/utils/appError';
import { createLocalVue, enableAutoDestroy, shallowMount, mount } from '@vue/test-utils';
import flushPromises from 'flush-promises';
import KBreadcrumbs from 'kolibri-design-system/lib/KBreadcrumbs';
import { ContentNodeKinds } from 'kolibri/constants';
import { useDevicesWithFilter } from 'kolibri-common/components/syncComponentSet/SelectDeviceModalGroup/useDevices';
import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
import { NetworkLocationResource } from 'kolibri-common/apiResources/NetworkLocationResource';
import useKResponsiveWindow from 'kolibri-design-system/lib/composables/useKResponsiveWindow';
import plugin_data from 'kolibri-plugin-data';
// eslint-disable-next-line import-x/named
import useBaseSearch, { useBaseSearchMock } from 'kolibri-common/composables/useBaseSearch';
// eslint-disable-next-line import-x/named
import useChannels, { useChannelsMock } from 'kolibri-common/composables/useChannels';
import useLanguagePreference from 'kolibri-common/composables/useLanguagePreference';
// eslint-disable-next-line import-x/named
import useUser, { useUserMock } from 'kolibri/composables/useUser';
import Modalities from 'kolibri-constants/Modalities';
import { coreString, coreStrings } from 'kolibri/uiText/commonCoreStrings';
import makeStore from '../../__tests__/utils/makeStore';
import notFound from '../../__tests__/utils/notFound';
import pending from '../../__tests__/utils/pending';
import CustomContentRenderer from '../ChannelRenderer/CustomContentRenderer';
import { PageNames } from '../../constants';
import TopicsPage, { pageTitleStrings } from '../TopicsPage';
import { setSeedingBaseLanguages } from '../../composables/useLanguageFilter';
import { languageFilterEmptyMessageStrings } from '../LanguageFilterEmptyMessage';

jest.mock('kolibri-common/components/syncComponentSet/SelectDeviceModalGroup/useDevices');
jest.mock('kolibri-plugin-data', () => {
  return {
    __esModule: true,
    default: {
      enableCustomChannelNav: jest.fn(() => false),
    },
  };
});

const CHANNEL_ID = 'channel-id';
const CHANNEL = {
  id: CHANNEL_ID,
  root: 'topic-id',
  name: 'channel',
  description: '',
};

const DEFAULT_TOPIC = {
  id: 'topic-id',
  title: 'topic',
  description: '',
  kind: ContentNodeKinds.TOPIC,
  is_leaf: false,
  channel_id: CHANNEL_ID,
  options: { modality: null },
  ancestors: [],
  parent: null,
  children: {
    results: [
      {
        title: 'child topic 1',
        kind: ContentNodeKinds.TOPIC,
        is_leaf: false,
        parent: 'topic-id',
        channel_id: CHANNEL_ID,
        options: { modality: null },
        ancestors: [{ id: 'topic-id', title: 'topic' }],
        children: {
          results: [
            { kind: ContentNodeKinds.VIDEO, is_leaf: true },
            { kind: ContentNodeKinds.VIDEO, is_leaf: true },
          ],
          more: null,
        },
      },
      {
        title: 'child topic 2',
        kind: ContentNodeKinds.TOPIC,
        is_leaf: false,
        parent: 'topic-id',
        channel_id: CHANNEL_ID,
        options: { modality: null },
        ancestors: [{ id: 'topic-id', title: 'topic' }],
        children: {
          results: [
            { kind: ContentNodeKinds.VIDEO, is_leaf: true },
            { kind: ContentNodeKinds.VIDEO, is_leaf: true },
          ],
          more: null,
        },
      },
    ],
    more: null,
  },
};

jest.mock('kolibri/client');
jest.mock('kolibri-common/apiResources/ContentNodeResource');
jest.mock('kolibri-common/apiResources/NetworkLocationResource');
jest.mock('kolibri/urls');
jest.mock('kolibri/composables/useUser');
jest.mock('kolibri-common/composables/useBaseSearch');
jest.mock('../../composables/useContentLink');
jest.mock('kolibri-common/composables/useChannels');
jest.mock('kolibri-design-system/lib/composables/useKResponsiveWindow');
// Needed to test anything using mount() where children use this composable
jest.mock('kolibri-common/composables/useLearningActivities');
jest.mock('kolibri/utils/appError');

const localVue = createLocalVue();
localVue.use(VueRouter);

const router = new VueRouter({
  routes: [
    // Use actual routes to avoid flooding of warning logs
    { path: '/topics_topic', name: PageNames.TOPICS_TOPIC },
    { path: '/topics_topic_search', name: PageNames.TOPICS_TOPIC_SEARCH },
  ],
});

describe('TopicsPage', () => {
  let store;

  enableAutoDestroy(afterEach);

  beforeEach(() => {
    useBaseSearch.mockImplementation(() =>
      useBaseSearchMock({
        displayingSearchResults: false,
        results: [],
        search: jest.fn(),
        searchResults: [],
        searchQuery: '',
        searchLoading: false,
        searchError: null,
        currentRoute: jest.fn(() => ({ name: PageNames.TOPICS_TOPIC, query: {} })),
      }),
    );

    useChannels.mockImplementation(() =>
      useChannelsMock({
        channelsMap: ref({
          [CHANNEL_ID]: CHANNEL,
        }),
        fetchChannels: jest.fn(() => Promise.resolve([CHANNEL])),
      }),
    );

    ContentNodeResource.fetchTree.mockClear();
    ContentNodeResource.fetchTree.mockResolvedValue(DEFAULT_TOPIC);

    useUser.mockImplementation(() => useUserMock());

    // Large-screen default; the small-screen tests override this.
    useKResponsiveWindow.mockImplementation(() => ({
      windowIsSmall: false,
      windowIsLarge: true,
      windowBreakpoint: ref(4),
    }));

    store = makeStore({});
    useDevicesWithFilter.mockReturnValue({
      devices: [
        {
          id: '1',
          available: true,
        },
      ],
    });
  });

  describe('excluding courses when fetching the topic tree', () => {
    async function fetchedParams() {
      shallowMount(TopicsPage, { store, localVue, router, propsData: { id: 'topic-id' } });
      await flushPromises();
      return ContentNodeResource.fetchTree.mock.calls[0][0].params;
    }

    it('excludes courses for a user without a role', async () => {
      expect((await fetchedParams()).exclude_modalities).toEqual(Modalities.COURSE);
    });

    it('includes courses for a user with a role', async () => {
      useUser.mockImplementation(() => useUserMock({ hasRole: true }));
      expect((await fetchedParams()).exclude_modalities).toBeNull();
    });

    it('excludes courses on a learn-only device, even for a user with a role', async () => {
      useUser.mockImplementation(() => useUserMock({ hasRole: true, isLearnerOnlyImport: true }));
      const params = await fetchedParams();
      expect(params.exclude_modalities).toEqual(Modalities.COURSE);
      // Coach content is not gated on the device being a learn-only device.
      expect(params.include_coach_content).toBe(true);
    });
  });

  describe('When current topic modality is CUSTOM_NAVIGATION and custom channel nav is enabled', () => {
    it('renders a CustomContentRenderer', async () => {
      plugin_data.enableCustomChannelNav.mockImplementation(() => true);

      useBaseSearch.mockImplementation(() => useBaseSearchMock());

      ContentNodeResource.fetchTree.mockResolvedValue({
        ...DEFAULT_TOPIC,
        options: { modality: 'CUSTOM_NAVIGATION' },
      });

      const wrapper = shallowMount(TopicsPage, {
        store: store,
        localVue,
        router,
      });
      await flushPromises();
      expect(wrapper.findComponent(CustomContentRenderer).exists()).toBe(true);
    });

    it('renders the topic title as the only h1, visually hidden', async () => {
      useBaseSearch.mockImplementation(() => useBaseSearchMock());
      ContentNodeResource.fetchTree.mockResolvedValue({
        ...DEFAULT_TOPIC,
        options: { modality: 'CUSTOM_NAVIGATION' },
        files: [],
      });
      render(TopicsPage, { router, store, props: { id: 'topic-id' } });
      await flushPromises();
      const headings = screen.getAllByRole('heading', { level: 1 });
      expect(headings).toHaveLength(1);
      expect(headings[0]).toHaveTextContent(DEFAULT_TOPIC.title);
      expect(headings[0]).toHaveClass('visuallyhidden');
    });
  });

  describe('Displaying the header', () => {
    it('displays breadcrumbs when not on a small screen', async () => {
      const wrapper = shallowMount(TopicsPage, {
        store: store,
        localVue,
        router,
      });
      await flushPromises();
      expect(wrapper.find("[data-testid='header-breadcrumbs']").exists()).toBe(true);
    });
  });

  it('displays the header with tabs when not on a small screen', async () => {
    const wrapper = shallowMount(TopicsPage, {
      store: store,
      localVue,
      router,
    });
    await flushPromises();
    expect(wrapper.findComponent({ name: 'TopicsHeader' }).exists()).toBe(true);
  });

  it('displays the topic title when page is not small', async () => {
    const wrapper = mount(TopicsPage, {
      store: store,
      localVue,
      router,
    });
    await flushPromises();
    expect(wrapper.find("[data-testid='header-title']").element).toHaveTextContent(
      DEFAULT_TOPIC.title,
    );
  });

  it('displays the topic title when page is small', async () => {
    useKResponsiveWindow.mockImplementation(() => ({
      windowIsSmall: true,
      windowIsLarge: false,
      windowBreakpoint: ref(0),
    }));
    const smallScreenWrapper = mount(TopicsPage, {
      store: store,
      localVue,
      router,
    });
    await flushPromises();
    expect(smallScreenWrapper.find("[data-testid='mobile-title']").element).toHaveTextContent(
      DEFAULT_TOPIC.title,
    );
  });

  it('renders the mobile header when the topic request fails', async () => {
    useKResponsiveWindow.mockImplementation(() => ({
      windowIsSmall: true,
      windowIsLarge: false,
      windowBreakpoint: ref(0),
    }));
    const requestError = new Error('Network error');
    ContentNodeResource.fetchTree.mockRejectedValue(requestError);

    render(TopicsPage, {
      router,
      store,
      props: { id: 'topic-id' },
    });
    await flushPromises();

    const header = screen.getByTestId('mobile-header');
    expect(screen.getByTestId('mobile-title').textContent.trim()).toBe('');
    expect(header.querySelector('img')).toBeNull();
    expect(handleApiError).toHaveBeenCalledWith({
      error: requestError,
      reloadOnReconnect: true,
      shouldThrow: false,
    });
  });

  describe('showing cards', () => {
    let wrapper;
    describe('on a small screen', () => {
      beforeEach(async () => {
        useKResponsiveWindow.mockImplementation(() => ({
          windowIsSmall: true,
          windowIsLarge: false,
          windowBreakpoint: ref(0),
        }));
        wrapper = shallowMount(TopicsPage, {
          store: store,
          localVue,
          router,
          computed: {
            breadcrumbs: () => [{}],
          },
        });
        await flushPromises();
      });

      it('shows breadcrumbs when screen is small', () => {
        expect(wrapper.find("[data-testid='mobile-breadcrumbs']").exists()).toBe(true);
      });
      it('displays folders button when there are topics and the screen is not large', () => {
        expect(wrapper.find("[data-testid='folders-button']").exists()).toBe(true);
      });
      it('displays the search bar when the screen is small', () => {
        expect(wrapper.find("[data-testid='library-search-bar']").exists()).toBe(true);
      });
      it('displays the filter pills when the screen is small', () => {
        expect(wrapper.find("[data-testid='horizontal-filter-pills']").exists()).toBe(true);
      });
    });

    describe('when showing search results', () => {
      let results;
      let wrapper;
      let searchResults;

      beforeEach(async () => {
        results = [
          {
            id: '1',
            title: 'Test Title 1',
            description: 'Test Description',
            kind: ContentNodeKinds.VIDEO,
          },
          {
            id: '2',
            title: 'Test Title 2',
            description: 'Test Description',
            kind: ContentNodeKinds.VIDEO,
          },
          {
            id: '3',
            title: 'Test Title 3',
            description: 'Test Description',
            kind: ContentNodeKinds.VIDEO,
          },
        ];

        jest.clearAllMocks();

        useBaseSearch.mockImplementation(() =>
          useBaseSearchMock({
            displayingSearchResults: true, // true here
            results, // those we just made above
            search: jest.fn(),
            searchQuery: '',
            searchLoading: false,
            searchError: null,
          }),
        );

        useChannels.mockImplementation(() =>
          useChannelsMock({
            channelsMap: ref({
              [CHANNEL_ID]: CHANNEL,
            }),
            fetchChannels: jest.fn(() => Promise.resolve([CHANNEL])),
          }),
        );

        ContentNodeResource.fetchTree.mockResolvedValue(DEFAULT_TOPIC);

        useKResponsiveWindow.mockImplementation(() => ({
          windowIsSmall: true,
          windowIsLarge: false,
          windowBreakpoint: ref(0),
        }));

        useDevicesWithFilter.mockReturnValue({
          devices: [
            {
              id: '1',
              available: true,
            },
          ],
        });

        wrapper = mount(TopicsPage, {
          store: store,
          localVue,
          router,
        });
        await flushPromises();
      });

      it('shows the search results', () => {
        searchResults = wrapper.find("[data-testid='search-results']");
        expect(searchResults.exists()).toBe(true);
      });
    });

    describe('when not displaying search results', () => {
      it('displays a grid of cards with the topics and their chidlren', async () => {
        jest.clearAllMocks();

        useBaseSearch.mockImplementation(() =>
          useBaseSearchMock({
            displayingSearchResults: false,
            results: [],
            search: jest.fn(),
            searchQuery: '',
            searchLoading: false,
            searchError: null,
          }),
        );
        useKResponsiveWindow.mockImplementation(() => ({
          windowIsSmall: true,
          windowIsLarge: false,
          windowBreakpoint: ref(0),
        }));
        wrapper = mount(TopicsPage, {
          store: store,
          localVue,
          router,
          computed: {
            contentsForDisplay: () => {
              return [
                {
                  id: '1',
                  title: 'test-title-1',
                  kind: ContentNodeKinds.TOPIC,
                  children: [
                    {
                      id: '1-1',
                      title: 'test-child-1',
                      kind: ContentNodeKinds.VIDEO,
                    },
                  ],
                },
                {
                  id: '2',
                  title: 'test-title-2',
                  kind: ContentNodeKinds.TOPIC,
                  children: [
                    {
                      id: '2-1',
                      title: 'test-child-2',
                      kind: ContentNodeKinds.VIDEO,
                    },
                  ],
                },
              ];
            },
          },
        });
        await flushPromises();
        expect(wrapper.find('[data-testid="topics"]').element).toHaveTextContent('test-title-1');
        expect(wrapper.find('[data-testid="topics"]').element).toHaveTextContent('test-title-2');
        expect(wrapper.find('[data-testid="children-cards-grid"]').exists()).toBe(true);
      });
    });
  });
  describe('learn page breadcrumbs', () => {
    function getElements(wrapper) {
      return {
        breadcrumbs: () => wrapper.findComponent(KBreadcrumbs),
        breadcrumbItems: () => wrapper.findComponent(KBreadcrumbs).props().items,
      };
    }
    describe('when in Topic Browsing mode', () => {
      it('shows correct breadcrumbs at a Channel', async () => {
        const wrapper = mount(TopicsPage, {
          store: store,
          localVue,
          router,
        });
        await flushPromises();
        const { breadcrumbItems } = getElements(wrapper);
        const bcs = breadcrumbItems();
        expect(bcs.length).toEqual(1);
        expect(bcs[0].link).toEqual(undefined);
        expect(bcs[0].text).toEqual(CHANNEL.name);
      });

      it('shows correct breadcrumbs at a non-Channel Topic', async () => {
        ContentNodeResource.fetchTree.mockResolvedValue(DEFAULT_TOPIC.children.results[0]);
        useBaseSearch.mockImplementation(() =>
          useBaseSearchMock({
            displayingSearchResults: false,
            results: [],
            search: jest.fn(),
            searchResults: [],
            searchQuery: '',
            searchLoading: false,
            searchError: null,
            currentRoute: jest.fn(() => ({ name: PageNames.TOPICS_TOPIC_SEARCH, query: {} })),
          }),
        );
        const wrapper = mount(TopicsPage, {
          store: store,
          localVue,
          router,
        });
        await flushPromises();
        const { breadcrumbItems } = getElements(wrapper);
        const bcs = breadcrumbItems();
        expect(bcs.length).toEqual(2);
        // Parent Channel Link
        expect(bcs[0].text).toEqual(CHANNEL.name);
        // Topic
        expect(bcs[1].text).toEqual(DEFAULT_TOPIC.children.results[0].title);
      });
    });

    // Not tested
    // breadcrumbs in Lessons Mode
  });

  describe('page title', () => {
    beforeEach(() => {
      document.title = '';
    });

    it('titles a channel root with its folders, under the header as the only h1', async () => {
      render(TopicsPage, { router, store, props: { id: 'topic-id' } });
      await flushPromises();
      expect(document.title).toBe(
        `${pageTitleStrings.documentTitleForChannel$({ channelTitle: CHANNEL.name })} - ${coreStrings.kolibriLabel$()}`,
      );
      const headings = screen.getAllByRole('heading', { level: 1 });
      expect(headings).toHaveLength(1);
      expect(headings[0]).toHaveTextContent(DEFAULT_TOPIC.title);
    });

    it('titles a subtopic with its title and channel', async () => {
      const subtopic = DEFAULT_TOPIC.children.results[0];
      ContentNodeResource.fetchTree.mockResolvedValue(subtopic);
      useBaseSearch.mockImplementation(() =>
        useBaseSearchMock({
          currentRoute: jest.fn(() => ({ name: PageNames.TOPICS_TOPIC_SEARCH, query: {} })),
        }),
      );
      render(TopicsPage, { router, store, props: { id: 'child-topic-id' } });
      await flushPromises();
      expect(document.title).toBe(
        `${subtopic.title} - ${CHANNEL.name} - ${coreStrings.kolibriLabel$()}`,
      );
    });
  });

  describe('language filter', () => {
    const PEER_ID = 'a'.repeat(32);
    const { noResourcesTitle$, showAllLanguagesAction$ } = languageFilterEmptyMessageStrings;
    let viewRouter;
    let search;

    function subfolder(title, { more = null } = {}) {
      return {
        id: `${title}-id`,
        title,
        kind: ContentNodeKinds.TOPIC,
        is_leaf: false,
        parent: 'topic-id',
        channel_id: CHANNEL_ID,
        children: {
          results: [
            {
              id: `${title}-resource`,
              title: `${title} resource`,
              kind: ContentNodeKinds.VIDEO,
              is_leaf: true,
              learning_activities: [],
            },
          ],
          more,
        },
      };
    }

    function folderOf(children, more = null) {
      return { ...DEFAULT_TOPIC, children: { results: children, more } };
    }

    // The tree endpoint omits `children` for a node with no visible children.
    function childlessFolder() {
      const { children, ...node } = DEFAULT_TOPIC; // eslint-disable-line no-unused-vars
      return node;
    }

    async function goTo(query, params = {}, name = PageNames.TOPICS_TOPIC) {
      await viewRouter
        .replace({ name, params: { id: 'topic-id', ...params }, query })
        .catch(() => {});
    }

    async function renderPage() {
      render({ render: h => h('router-view') }, { store, router: viewRouter });
      await flushPromises();
    }

    function folderHeading(name) {
      return screen.queryByRole('heading', { level: 2, name });
    }

    function emptyMessageTitle() {
      return screen.queryByTestId('language-filter-empty-title');
    }

    function showAllLanguagesButton() {
      return screen.getByRole('button', { name: showAllLanguagesAction$() });
    }

    function requestedLanguages() {
      return ContentNodeResource.fetchTree.mock.calls.map(([{ params }]) => params.base_languages);
    }

    beforeEach(async () => {
      viewRouter = new VueRouter({
        routes: [
          {
            path: '/topics/:deviceId([a-f0-9]{32})?/t/:id/search',
            name: PageNames.TOPICS_TOPIC_SEARCH,
            component: TopicsPage,
            props: true,
          },
          {
            path: '/topics/:deviceId([a-f0-9]{32})?/t/:id/:subtopic?/folders',
            name: PageNames.TOPICS_TOPIC,
            component: TopicsPage,
            props: true,
          },
        ],
      });
      search = jest.fn();
      useBaseSearch.mockImplementation(() =>
        useBaseSearchMock({
          displayingSearchResults: false,
          search,
          currentRoute: () => viewRouter.currentRoute,
        }),
      );
      handleApiError.mockClear();
      ContentNodeResource.retrieve.mockReset();
      ContentNodeResource.retrieve.mockResolvedValue(DEFAULT_TOPIC);
      ContentNodeResource.fetchTree.mockReset();
      ContentNodeResource.fetchTree.mockImplementation(({ params }) =>
        Promise.resolve(folderOf([subfolder(params.base_languages || 'all')])),
      );
      await goTo({ base_languages: 'es' });
    });

    it('requests the tree in the language of the route', async () => {
      await renderPage();
      expect(requestedLanguages()).toEqual(['es']);
      expect(folderHeading('es')).toBeInTheDocument();
      expect(emptyMessageTitle()).not.toBeInTheDocument();
    });

    it('sends one tree request, and lists the folder, when the seed replace lands', async () => {
      await goTo({});
      setSeedingBaseLanguages('es');
      try {
        const tree = pending();
        ContentNodeResource.fetchTree.mockReturnValue(tree.promise);
        await renderPage();
        await goTo({ base_languages: 'es' });
        tree.resolve(folderOf([subfolder('es')]));
      } finally {
        setSeedingBaseLanguages(null);
      }
      await flushPromises();
      expect(requestedLanguages()).toEqual(['es']);
      expect(folderHeading('es')).toBeInTheDocument();
    });

    it('requests the tree once more and updates the listing when the language changes', async () => {
      await renderPage();
      await goTo({ base_languages: 'fr' });
      await flushPromises();
      expect(requestedLanguages()).toEqual(['es', 'fr']);
      expect(folderHeading('fr')).toBeInTheDocument();
      expect(folderHeading('es')).not.toBeInTheDocument();
    });

    it('keeps the search bar while the tree of a new language loads', async () => {
      await renderPage();
      const searchBar = screen.getByRole('combobox');
      ContentNodeResource.fetchTree.mockReturnValue(pending().promise);
      await goTo({ base_languages: 'fr' });
      await flushPromises();
      expect(folderHeading('es')).not.toBeInTheDocument();
      expect(screen.getByRole('combobox')).toBe(searchBar);
    });

    it('searches once for a language change', async () => {
      useBaseSearch.mockImplementation(({ descendant }) => {
        watch(descendant, value => value && search());
        return useBaseSearchMock({ search, currentRoute: () => viewRouter.currentRoute });
      });
      await renderPage();
      search.mockClear();
      await goTo({ base_languages: 'fr' });
      await flushPromises();
      expect(search).toHaveBeenCalledTimes(1);
    });

    it('searches in the new folder when the folder changes', async () => {
      let scope;
      useBaseSearch.mockImplementation(({ descendant }) => {
        scope = descendant;
        return useBaseSearchMock({ search, currentRoute: () => viewRouter.currentRoute });
      });
      ContentNodeResource.fetchTree.mockImplementation(({ id }) =>
        Promise.resolve({ ...folderOf([subfolder(id)]), id, title: id }),
      );
      await renderPage();
      await goTo({ base_languages: 'es' }, { id: 'other-id' });
      await flushPromises();
      expect(scope.value.id).toBe('other-id');
    });

    it('keeps the newer language listing when an older response lands last', async () => {
      const es = pending();
      ContentNodeResource.fetchTree.mockReturnValueOnce(es.promise);
      await renderPage();
      await goTo({ base_languages: 'fr' });
      await flushPromises();
      es.resolve(folderOf([subfolder('es')]));
      await flushPromises();
      expect(folderHeading('fr')).toBeInTheDocument();
      expect(folderHeading('es')).not.toBeInTheDocument();
    });

    it('drops more folders of the previous language that land after a change', async () => {
      const more = { id: 'topic-id', params: { base_languages: 'es', next__gt: 1 } };
      const esMore = pending();
      ContentNodeResource.fetchTree
        .mockResolvedValueOnce(folderOf([subfolder('es')], more))
        .mockReturnValueOnce(esMore.promise);
      await renderPage();
      const topics = within(screen.getByTestId('topics'));
      await userEvent.click(topics.getByRole('button', { name: coreString('viewMoreAction') }));
      expect(ContentNodeResource.fetchTree).toHaveBeenLastCalledWith(more);
      await goTo({ base_languages: 'fr' });
      await flushPromises();
      esMore.resolve(folderOf([subfolder('es more')]));
      await flushPromises();
      expect(folderHeading('fr')).toBeInTheDocument();
      expect(folderHeading('es more')).not.toBeInTheDocument();
    });

    it('drops more resources of the open subfolder in the previous language', async () => {
      const more = { id: 'es-id', params: { base_languages: 'es', next__gt: 1 } };
      const esMore = pending();
      ContentNodeResource.fetchTree
        .mockResolvedValueOnce(folderOf([subfolder('es', { more })]))
        .mockReturnValueOnce(esMore.promise)
        .mockResolvedValueOnce(folderOf([{ ...subfolder('fr'), id: 'es-id' }]));
      await goTo({ base_languages: 'es' }, { subtopic: 'es-id' });
      await renderPage();
      const topics = within(screen.getByTestId('topics'));
      await userEvent.click(topics.getByText(coreString('viewMoreAction')));
      expect(ContentNodeResource.fetchTree).toHaveBeenLastCalledWith(more);
      await goTo({ base_languages: 'fr' }, { subtopic: 'es-id' });
      await flushPromises();
      esMore.resolve(subfolder('late es'));
      await flushPromises();
      expect(screen.getByTestId('topics')).toHaveTextContent('fr resource');
      expect(screen.getByTestId('topics')).not.toHaveTextContent('late es resource');
    });

    it('lists more folders when they land', async () => {
      const more = { id: 'topic-id', params: { base_languages: 'es', next__gt: 1 } };
      ContentNodeResource.fetchTree
        .mockResolvedValueOnce(folderOf([subfolder('es')], more))
        .mockResolvedValueOnce(folderOf([subfolder('es more')]));
      await renderPage();
      const topics = within(screen.getByTestId('topics'));
      await userEvent.click(topics.getByRole('button', { name: coreString('viewMoreAction') }));
      await flushPromises();
      expect(folderHeading('es')).toBeInTheDocument();
      expect(folderHeading('es more')).toBeInTheDocument();
    });

    it('keeps the listed folders when no later folder is in the language', async () => {
      const more = { id: 'topic-id', params: { base_languages: 'es', next__gt: 1 } };
      ContentNodeResource.fetchTree
        .mockResolvedValueOnce(folderOf([subfolder('es')], more))
        .mockResolvedValueOnce(childlessFolder());
      await renderPage();
      const topics = within(screen.getByTestId('topics'));
      const viewMore = { name: coreString('viewMoreAction') };
      await userEvent.click(topics.getByRole('button', viewMore));
      await flushPromises();
      expect(ContentNodeResource.fetchTree).toHaveBeenLastCalledWith(more);
      expect(handleApiError).not.toHaveBeenCalled();
      expect(folderHeading('es')).toBeInTheDocument();
      expect(topics.queryByRole('button', viewMore)).not.toBeInTheDocument();
    });

    describe('while more resources of an opened subfolder load', () => {
      const more = { id: 'es-id', params: { base_languages: 'es', next__gt: 1 } };
      let esMore;

      function openSubfolder(subtopic) {
        return goTo({ base_languages: 'es' }, { subtopic });
      }

      beforeEach(async () => {
        esMore = pending();
        ContentNodeResource.fetchTree
          .mockResolvedValueOnce(folderOf([subfolder('es', { more }), subfolder('other')]))
          .mockReturnValue(esMore.promise);
        await renderPage();
        await openSubfolder('es-id');
      });

      it('offers "View more" only once they land', async () => {
        const topics = within(screen.getByTestId('topics'));
        expect(ContentNodeResource.fetchTree).toHaveBeenLastCalledWith(more);
        expect(topics.queryByText(coreString('viewMoreAction'))).not.toBeInTheDocument();
        esMore.resolve(subfolder('late', { more: { ...more } }));
        await flushPromises();
        expect(topics.getByText(coreString('viewMoreAction'))).toBeInTheDocument();
      });

      it('lists them once when the subfolder is left and reopened', async () => {
        await openSubfolder('other-id');
        await openSubfolder('es-id');
        esMore.resolve(subfolder('late'));
        await flushPromises();
        const cards = within(screen.getByTestId('children-cards-grid'));
        expect(cards.getAllByRole('link')).toHaveLength(2);
      });

      it('keeps them when the same request fails after the subfolder is reopened', async () => {
        const repeated = pending();
        ContentNodeResource.fetchTree.mockReturnValue(repeated.promise);
        await openSubfolder('other-id');
        await openSubfolder('es-id');
        esMore.resolve(subfolder('late'));
        await flushPromises();
        repeated.reject(new Error('Network error'));
        await flushPromises();
        expect(handleApiError).not.toHaveBeenCalled();
      });
    });

    it('keeps the resources of the open subfolder when no later one is in the language', async () => {
      const more = { id: 'es-id', params: { base_languages: 'es', next__gt: 1 } };
      ContentNodeResource.fetchTree
        .mockResolvedValueOnce(folderOf([subfolder('es', { more })]))
        .mockResolvedValueOnce(childlessFolder());
      await goTo({ base_languages: 'es' }, { subtopic: 'es-id' });
      await renderPage();
      const topics = within(screen.getByTestId('topics'));
      // jsdom follows a clicked `<a>` with no `href`, which clears the route.
      topics.getByText(coreString('viewMoreAction')).closest('a').focus();
      await userEvent.keyboard('{Enter}');
      await flushPromises();
      expect(ContentNodeResource.fetchTree).toHaveBeenLastCalledWith(more);
      expect(handleApiError).not.toHaveBeenCalled();
      expect(screen.getByTestId('topics')).toHaveTextContent('es resource');
      expect(topics.queryByText(coreString('viewMoreAction'))).not.toBeInTheDocument();
    });

    it.each([
      ['is not found', () => Promise.reject(notFound())],
      ['has no children', () => Promise.resolve(childlessFolder())],
      [
        'has only folders with nothing to list',
        () =>
          Promise.resolve(
            folderOf([{ ...subfolder('es'), children: { results: [], more: null } }]),
          ),
      ],
    ])('offers to show all languages when the filtered tree %s', async (_, filteredTree) => {
      ContentNodeResource.fetchTree.mockImplementation(({ params }) =>
        params.base_languages ? filteredTree() : Promise.resolve(folderOf([subfolder('all')])),
      );
      await renderPage();
      expect(emptyMessageTitle()).toHaveTextContent(noResourcesTitle$());
      expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(DEFAULT_TOPIC.title);
      expect(handleApiError).not.toHaveBeenCalled();
      expect(viewRouter.currentRoute.name).toBe(PageNames.TOPICS_TOPIC);
    });

    it('offers to show all languages when the filter leaves one folder with no children', async () => {
      const { children, ...childless } = subfolder('es'); // eslint-disable-line no-unused-vars
      ContentNodeResource.fetchTree.mockResolvedValue(folderOf([childless]));
      await goTo({ base_languages: 'es', skip: 'true' });
      await renderPage();
      expect(emptyMessageTitle()).toHaveTextContent(noResourcesTitle$());
      expect(handleApiError).not.toHaveBeenCalled();
    });

    it('offers to show all languages when the filter leaves out the open subfolder', async () => {
      await goTo({ base_languages: 'es' }, { subtopic: 'fr-id' });
      await renderPage();
      expect(emptyMessageTitle()).toHaveTextContent(noResourcesTitle$());
    });

    it.each([
      ['large', false],
      ['small', true],
    ])(
      'lists all languages and focuses the search bar on a %s screen, leaving the preference',
      async (_, windowIsSmall) => {
        useKResponsiveWindow.mockImplementation(() => ({
          windowIsSmall,
          windowIsLarge: !windowIsSmall,
          windowBreakpoint: ref(windowIsSmall ? 0 : 4),
        }));
        const { languagePreference } = useLanguagePreference();
        const storedPreference = languagePreference.value;
        expect(storedPreference).not.toBe('');
        const allLanguages = pending();
        ContentNodeResource.fetchTree.mockImplementation(({ params }) =>
          params.base_languages ? Promise.reject(notFound()) : allLanguages.promise,
        );
        await renderPage();
        await userEvent.click(showAllLanguagesButton());
        // jsdom lets the closed menu of a resource card take focus while `display: none`.
        expect(screen.getByRole('combobox')).toHaveFocus();
        allLanguages.resolve(folderOf([subfolder('all')]));
        await flushPromises();
        expect(folderHeading('all')).toBeInTheDocument();
        expect(emptyMessageTitle()).not.toBeInTheDocument();
        expect(viewRouter.currentRoute.query.base_languages).toBe('');
        expect(languagePreference.value).toBe(storedPreference);
      },
    );

    it.each([
      ['only resources', { base_languages: 'es' }, () => subfolder('all').children.results, false],
      ['only one folder', { base_languages: 'es', skip: 'true' }, () => [subfolder('all')], true],
    ])(
      'stays in the open folder when all languages list %s',
      async (_, query, children, listsFolder) => {
        ContentNodeResource.fetchTree.mockImplementation(({ params }) =>
          params.base_languages
            ? Promise.reject(notFound())
            : Promise.resolve(folderOf(children())),
        );
        await goTo(query);
        await renderPage();
        const { path } = viewRouter.currentRoute;
        await userEvent.click(showAllLanguagesButton());
        await flushPromises();
        expect(ContentNodeResource.fetchTree).toHaveBeenCalledTimes(2);
        expect(emptyMessageTitle()).not.toBeInTheDocument();
        expect(Boolean(folderHeading('all'))).toBe(listsFolder);
        expect(viewRouter.currentRoute.path).toBe(path);
      },
    );

    it('does not offer to show all languages in a folder that is empty without the filter', async () => {
      await goTo({ base_languages: '' });
      ContentNodeResource.fetchTree.mockImplementation(() => Promise.resolve(childlessFolder()));
      await renderPage();
      expect(emptyMessageTitle()).not.toBeInTheDocument();
    });

    it.each([
      ['a folder that does not exist', 'es', () => Promise.reject(notFound())],
      ['a folder not found without a language filter', '', () => Promise.resolve(DEFAULT_TOPIC)],
    ])('reports %s', async (_, base_languages, retrieve) => {
      await goTo({ base_languages });
      ContentNodeResource.fetchTree.mockImplementation(() => Promise.reject(notFound()));
      ContentNodeResource.retrieve.mockImplementation(retrieve);
      await renderPage();
      expect(handleApiError).toHaveBeenCalledWith(
        expect.objectContaining({
          error: expect.objectContaining({ response: { status: 404 } }),
          reloadOnReconnect: true,
        }),
      );
      expect(emptyMessageTitle()).not.toBeInTheDocument();
    });

    it("links a folder's View all to its page after its listing was only resources", async () => {
      await goTo({ base_languages: '' }, {}, PageNames.TOPICS_TOPIC_SEARCH);
      ContentNodeResource.fetchTree.mockResolvedValue(
        folderOf([subfolder('one', { more: { id: 'one-id', params: {} } }), subfolder('two')]),
      );
      await renderPage();
      expect(screen.getByRole('link', { name: coreString('viewAll') })).toHaveAttribute(
        'href',
        '#/topics/t/topic-id/one-id/folders?base_languages=',
      );
    });

    it.each([
      ['0.21.0', ['es', 'fr']],
      ['0.20.0', [undefined]],
    ])('on a peer at %s, requests the languages %p', async (kolibri_version, languages) => {
      NetworkLocationResource.retrieve.mockResolvedValue({
        id: PEER_ID,
        instance_id: PEER_ID,
        base_url: 'http://peer',
        kolibri_version,
      });
      await goTo({ base_languages: 'es' }, { deviceId: PEER_ID });
      await renderPage();
      await goTo({ base_languages: 'fr' }, { deviceId: PEER_ID });
      await flushPromises();
      expect(requestedLanguages()).toStrictEqual(languages);
    });
  });
});
