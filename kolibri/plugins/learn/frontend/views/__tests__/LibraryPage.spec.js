import { mount, shallowMount, createLocalVue, enableAutoDestroy } from '@vue/test-utils';
import { render, screen, within } from '@testing-library/vue';
import userEvent from '@testing-library/user-event';
import flushPromises from 'flush-promises';
import Vuex, { Store } from 'vuex';
import VueRouter from 'vue-router';
import { ref } from 'vue';
import { set } from '@vueuse/core';
import KCircularLoader from 'kolibri-design-system/lib/loaders/KCircularLoader';
import useKResponsiveWindow from 'kolibri-design-system/lib/composables/useKResponsiveWindow';
import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
import { coreString, coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { handleApiError } from 'kolibri/utils/appError';
// eslint-disable-next-line import-x/named
import useUser, { useUserMock } from 'kolibri/composables/useUser';
/* eslint-disable import-x/named */
import useBaseSearch, { useBaseSearchMock } from 'kolibri-common/composables/useBaseSearch';
import useChannels, { useChannelsMock } from 'kolibri-common/composables/useChannels';
/* eslint-enable import-x/named */
import { pageLoading } from 'kolibri-common/composables/usePageLoading';
import pending from '../../__tests__/utils/pending';
import { PageNames } from '../../constants';
import { learnStrings } from '../commonLearnStrings';
import { pageTitleStrings } from '../LibraryPage/NoResourcePage';
import LibraryPage from '../LibraryPage';
import { languagePreferenceChipStrings } from '../LibraryPage/LanguagePreferenceChip';
import SearchFiltersSidePanel from '../SearchFiltersSidePanel';
import OtherLibraries from '../LibraryPage/OtherLibraries';
/* eslint-disable import-x/named */
import usePinnedDevices, { usePinnedDevicesMock } from '../../composables/usePinnedDevices';
import useDevices, { useDevicesMock, setCurrentDevice } from '../../composables/useDevices';
/* eslint-enable import-x/named */
import { currentDeviceData } from '../../composables/currentDeviceData';
import { setSeedingBaseLanguages } from '../../composables/useLanguageFilter';
import { languageFilterEmptyMessageStrings } from '../LanguageFilterEmptyMessage';

jest.mock('kolibri/utils/appError');
jest.mock('kolibri-plugin-data', () => ({
  __esModule: true,
  default: { baseLanguageLabels: [{ id: 'es', lang_name: 'Español' }] },
}));

const mockLockrStore = {};
jest.mock('lockr', () => ({
  get: jest.fn((key, missing) => (key in mockLockrStore ? mockLockrStore[key] : missing)),
  set: jest.fn((key, value) => {
    mockLockrStore[key] = value;
  }),
}));

const localVue = createLocalVue();
localVue.use(Vuex);
localVue.use(VueRouter);
const router = new VueRouter({
  routes: [
    {
      path: '/',
      name: PageNames.TOPICS_TOPIC,
    },
    {
      path: '/library/:deviceId?',
      name: PageNames.LIBRARY,
    },
  ],
});

const CHANNEL_ID = 'channel-id';
const CHANNEL = {
  id: CHANNEL_ID,
  name: 'test channel',
  root: 'test root',
  thumbnail: 'test thumbnail',
};

jest.mock('kolibri-common/composables/useChannels');
jest.mock('../../composables/useCardLayoutSpan');
jest.mock('../../composables/currentDeviceData');
jest.mock('../../composables/useDevices');
jest.mock('../../composables/useLearnerResources');
jest.mock('kolibri-common/composables/useLearningActivities');
jest.mock('../../composables/useContentLink');
jest.mock('../../composables/usePinnedDevices');
jest.mock('kolibri-common/composables/usePageLoading');
jest.mock('kolibri-common/composables/useBaseSearch');
jest.mock('kolibri/composables/useUser');
jest.mock('kolibri/composables/useTotalProgress');
jest.mock('kolibri-design-system/lib/composables/useKResponsiveWindow');
jest.mock('kolibri-common/apiResources/ContentNodeResource');
jest.mock('kolibri-common/apiResources/NetworkLocationResource');
jest.mock('kolibri/urls');
jest.mock('kolibri-common/components/syncComponentSet/SelectDeviceModalGroup/useDevices', () => ({
  __esModule: true,
  default: () => ({ hasFetched: false, devices: [] }),
}));

// KModal 5.9.0 pulls focus back from any other open KModal without end, which hangs Jest.
jest.mock('../../../../device/frontend/views/PostSetupModalGroup.vue', () => ({
  name: 'PostSetupModalGroup',
  render: h => h('div', { attrs: { 'data-testid': 'post-setup-modals' } }),
}));

function makeStore(state = {}) {
  return new Store({
    state: { core: {}, ...state },
    getters: {},
    mutations: {
      SET_WELCOME_MODAL_VISIBLE: jest.fn(),
    },
  });
}

async function makeWrapper({ options, fullMount = false } = {}) {
  const store = makeStore();
  let wrapper;
  if (fullMount) {
    wrapper = mount(LibraryPage, { store, localVue, router, ...options });
  } else {
    wrapper = shallowMount(LibraryPage, { store, localVue, router, ...options });
  }
  await flushPromises();
  return wrapper;
}

function mockPeer(kolibriVersion = '0.21.0') {
  currentDeviceData.mockReturnValue({
    baseurl: 'http://peer',
    deviceName: 'peer',
    instanceId: 'peer-id',
    kolibriVersion,
  });
  setCurrentDevice.mockImplementation(id => Promise.resolve({ id, base_url: 'http://peer' }));
}

describe('LibraryPage', () => {
  enableAutoDestroy(afterEach);

  beforeEach(() => {
    // reset back to defaults
    useKResponsiveWindow.mockImplementation(() => ({
      windowBreakpoint: 4,
      windowIsLarge: true,
      windowIsMedium: false,
      windowIsSmall: false,
    }));
    useChannels.mockImplementation(() =>
      useChannelsMock({
        channelsMap: {
          [CHANNEL_ID]: CHANNEL,
        },
        fetchChannels: jest.fn(() => Promise.resolve([CHANNEL])),
      }),
    );
    ContentNodeResource.list.mockImplementation(() =>
      Promise.resolve([{ id: 'test', title: 'test', channel_id: CHANNEL_ID }]),
    );
  });
  describe('skip navigation', () => {
    it("names the main landmark by the page's own heading", async () => {
      const wrapper = await makeWrapper();
      const main = wrapper.find('main.main-grid');
      const heading = wrapper.find(`#${main.attributes('aria-labelledby')}`);
      expect(heading.element.tagName).toBe('H1');
      expect(heading.text()).toBe(coreString('yourLibrary'));
      expect(main.attributes('aria-label')).toBeUndefined();
    });
  });

  describe('focus', () => {
    it('moves focus to the search bar when the filter pills lose it', async () => {
      const focus = jest.fn();
      const wrapper = await makeWrapper({
        options: {
          stubs: {
            LibrarySearchBar: { template: '<div />', methods: { focus } },
          },
        },
      });
      wrapper.findComponent({ name: 'HorizontalFilterPills' }).vm.$emit('focusLost');
      expect(focus).toHaveBeenCalled();
    });
  });

  describe('search bar', () => {
    it('is visible when channels are available', async () => {
      const wrapper = await makeWrapper();
      expect(wrapper.find('[data-testid="library-search-bar"').element).toBeTruthy();
    });
    it('is hidden when library is empty and no deviceId', async () => {
      const wrapper = await makeWrapper({ rootNodes: [] });
      await wrapper.setData({ isLocalLibraryEmpty: true });
      expect(wrapper.find('[data-testid="library-search-bar"').element).toBeFalsy();
    });
  });

  describe('filter modal', () => {
    it('filter modal is not displayed by default', async () => {
      const wrapper = await makeWrapper();
      expect(wrapper.findComponent(SearchFiltersSidePanel).exists()).toBe(false);
    });
    it('displays filter modal when showFilterModal is true', async () => {
      const wrapper = await makeWrapper();
      await wrapper.setData({ showFilterModal: true });
      expect(wrapper.findComponent(SearchFiltersSidePanel).exists()).toBe(true);
    });
  });

  describe('displaying channels and recent/popular content', () => {
    beforeAll(() => {
      useBaseSearch.mockImplementation(() => useBaseSearchMock({ displayingSearchResults: false }));
    });
    /* useBaseSearch#displayingSearchResults is falsy and there are rootNodes */
    it('displays a grid of channel cards', async () => {
      const wrapper = await makeWrapper();
      expect(wrapper.find('[data-testid="channels"').element).toBeTruthy();
      expect(wrapper.find("[data-testid='channel-cards']").exists()).toBe(true);
    });
    it('displays a ResumableContentGrid', async () => {
      const wrapper = await makeWrapper();
      expect(wrapper.find('[data-testid="channels"').element).toBeTruthy();
      expect(wrapper.findComponent({ name: 'ResumableContentGrid' }).exists()).toBe(true);
    });
  });

  describe('when page is loading', () => {
    it('shows a KCircularLoader', async () => {
      useBaseSearch.mockImplementation(() => useBaseSearchMock({ searchLoading: true }));
      const wrapper = await makeWrapper();
      expect(wrapper.findComponent(KCircularLoader).exists()).toBeTruthy();
    });
  });

  describe('nothing in library label', () => {
    beforeAll(() => {
      useBaseSearch.mockImplementation(() => useBaseSearchMock({ displayingSearchResults: false }));
    });
    it('display when no channels are available', async () => {
      const wrapper = await makeWrapper({ rootNodes: [] });
      await wrapper.setData({ isLocalLibraryEmpty: true });
      await wrapper.setData({ isNetworkLibraryAvailable: true });
      expect(wrapper.find('[data-testid="channels"').element).toBeTruthy();
      expect(wrapper.find('[data-testid="nothing-in-lib-label"').element).toBeTruthy();
    });
    it('hide when channels are available', async () => {
      const wrapper = await makeWrapper({ rootNodes: [] });
      expect(wrapper.find('[data-testid="channels"').element).toBeTruthy();
      expect(wrapper.find('[data-testid="nothing-in-lib-label"').element).toBeFalsy();
    });
  });

  describe('Resumable content', () => {
    beforeAll(() => {
      useBaseSearch.mockImplementation(() => useBaseSearchMock({ displayingSearchResults: false }));
    });
    it('show content', async () => {
      const wrapper = await makeWrapper();
      expect(wrapper.find('[data-testid="channels"').element).toBeTruthy();
      expect(wrapper.find('[data-testid="resumable-content"').element).toBeTruthy();
    });
    it('hide content', async () => {
      const wrapper = await makeWrapper({
        options: {
          propsData: {
            deviceId: 'abc123',
          },
        },
      });
      expect(wrapper.find('[data-testid="channels"').element).toBeTruthy();
      expect(wrapper.find('[data-testid="resumable-content"').element).toBeFalsy();
    });
  });

  describe('Other Libraries', () => {
    let wrapper;
    const translations = {
      otherLibraries: 'Other',
      searchingOtherLibrary: 'Searching',
      noOtherLibraries: 'None',
      showingAllLibraries: 'Showing',
      moreLibraries: 'More',
      pinned: 'Pinned',
    };
    async function makeOtherLibrariesWrapper({ options } = {}) {
      const wrapper = shallowMount(OtherLibraries, {
        localVue,
        router,
        ...options,
        propsData: {
          injectedtr: msgId => translations[msgId], // mock the translation function
          showAllLanguages: jest.fn(),
        },
      });
      await flushPromises();
      return wrapper;
    }
    beforeEach(() => {
      useUser.mockImplementation(() => ({ isUserLoggedIn: true }));
      useBaseSearch.mockImplementation(() => useBaseSearchMock({ displayingSearchResults: false }));
    });

    it('show other libraries', async () => {
      wrapper = await makeWrapper();
      expect(wrapper.find('[data-testid="other-libraries"').element).toBeTruthy();
    });

    describe('Loading status', () => {
      it('display "searching" label', async () => {
        useDevices.mockImplementation(() =>
          useDevicesMock({
            isLoadingChannels: true,
          }),
        );
        wrapper = await makeOtherLibrariesWrapper();
        expect(wrapper.find('[data-testid="searching"').isVisible()).toBe(true);
        expect(wrapper.find('[data-testid="searching-label"').text()).toEqual(
          translations.searchingOtherLibrary,
        );
      });
      it('display "showing all" label', async () => {
        useDevices.mockImplementation(() =>
          useDevicesMock({
            isLoadingChannels: false,
            networkDevicesWithChannels: [
              { instance_id: '1' },
              { instance_id: '2' },
              { instance_id: '3' },
              { instance_id: '4' },
            ],
          }),
        );
        wrapper = await makeOtherLibrariesWrapper();
        expect(wrapper.find('[data-testid="showing-all"').isVisible()).toBe(true);
        expect(wrapper.find('[data-testid="showing-all-label"').text()).toEqual(
          translations.showingAllLibraries,
        );
      });
      it('display "no other" label', async () => {
        useDevices.mockImplementation(() =>
          useDevicesMock({
            isLoadingChannels: false,
          }),
        );
        wrapper = await makeOtherLibrariesWrapper();
        expect(wrapper.find('[data-testid="no-other"').isVisible()).toBe(true);
        expect(wrapper.find('[data-testid="no-other-label"').text()).toEqual(
          translations.noOtherLibraries,
        );
      });
      it('display "pinned" label', async () => {
        usePinnedDevices.mockImplementation(() =>
          usePinnedDevicesMock({
            pinnedDevicesExist: jest.fn(() => true),
            unpinnedDevicesExist: jest.fn(() => true),
            pinnedDevices: [{ instance_id: '1' }],
            unpinnedDevices: [{ instance_id: '2' }, { instance_id: '3' }, { instance_id: '4' }],
          }),
        );
        useDevices.mockImplementation(() =>
          useDevicesMock({
            deviceChannelsMap: {
              1: [CHANNEL],
              2: [CHANNEL],
              3: [CHANNEL],
              4: [CHANNEL],
            },
            networkDevicesWithChannels: [
              { instance_id: '1' },
              { instance_id: '2' },
              { instance_id: '3' },
              { instance_id: '4' },
            ],
          }),
        );
        wrapper = await makeOtherLibrariesWrapper();
        const pinnedLabel = wrapper.find('[data-testid="pinned-label"');
        expect(pinnedLabel.element).toBeTruthy();
        expect(pinnedLabel.text()).toEqual(translations.pinned);
        expect(wrapper.find('[data-testid="pinned-resources"').element).toBeTruthy();
      });
      it('display "more" label', async () => {
        usePinnedDevices.mockImplementation(() =>
          usePinnedDevicesMock({
            pinnedDevicesExist: jest.fn(() => true),
            unpinnedDevicesExist: jest.fn(() => true),
            pinnedDevices: [{ instance_id: '1' }],
            unpinnedDevices: [{ instance_id: '2' }, { instance_id: '3' }, { instance_id: '4' }],
          }),
        );
        useDevices.mockImplementation(() =>
          useDevicesMock({
            deviceChannelsMap: {
              1: [CHANNEL],
              2: [CHANNEL],
              3: [CHANNEL],
              4: [CHANNEL],
            },
            networkDevicesWithChannels: [
              { instance_id: '1' },
              { instance_id: '2' },
              { instance_id: '3' },
              { instance_id: '4' },
            ],
          }),
        );
        wrapper = await makeOtherLibrariesWrapper();
        const moreLabel = wrapper.find('[data-testid="more-label"');
        expect(moreLabel.element).toBeTruthy();
        expect(moreLabel.text()).toEqual(translations.moreLibraries);
        expect(wrapper.find('[data-testid="more-devices"').element).toBeTruthy();
      });
    });
  });

  describe('SearchResultsGrid', () => {
    beforeEach(() => {
      useBaseSearch.mockImplementation(() => useBaseSearchMock({ displayingSearchResults: true }));
    });
    it('display search results grid', async () => {
      const wrapper = await makeWrapper();
      expect(wrapper.find('[data-testid="search-results"').element).toBeTruthy();
    });
  });

  describe('HorizontalFilterPills', () => {
    beforeAll(() => {
      useBaseSearch.mockImplementation(() => useBaseSearchMock({ displayingSearchResults: false }));
    });
    it('displays horizontal filter pills when not searching and library not empty', async () => {
      const wrapper = await makeWrapper();
      expect(wrapper.find('[data-testid="horizontal-filter-pills"').element).toBeTruthy();
    });
  });

  describe('SidePanelModal', () => {
    it('display side panel modal if local libraries are available', async () => {
      const wrapper = await makeWrapper();
      await wrapper.setData({ metadataSidePanelContent: { learning_activities: [] } });
      expect(wrapper.find('[data-testid="side-panel-modal"').element).toBeTruthy();
    });
  });

  describe('page title', () => {
    beforeEach(() => {
      document.title = '';
      useBaseSearch.mockImplementation(() => useBaseSearchMock({ displayingSearchResults: false }));
    });

    async function renderPage() {
      render(LibraryPage, { store: makeStore(), router });
      await flushPromises();
    }

    it('titles the library "Learn", with "Your library" as the only h1', async () => {
      useUser.mockImplementation(() => useUserMock({ isUserLoggedIn: true }));
      await renderPage();
      expect(screen.getByTestId('other-libraries')).toBeInTheDocument();
      expect(document.title).toBe(`${learnStrings.learnLabel$()} - ${coreStrings.kolibriLabel$()}`);
      const headings = screen.getAllByRole('heading', { level: 1 });
      expect(headings).toHaveLength(1);
      expect(headings[0]).toHaveTextContent(coreStrings.yourLibrary$());
    });

    it('titles an empty library "Resource unavailable", with one h1', async () => {
      useUser.mockImplementation(() => useUserMock());
      ContentNodeResource.list.mockImplementation(() => Promise.resolve([]));
      await renderPage();
      expect(document.title).toBe(
        `${pageTitleStrings.documentTitle$()} - ${coreStrings.kolibriLabel$()}`,
      );
      expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
    });

    it('gives search results a hidden "Learn" h1', async () => {
      useUser.mockImplementation(() => useUserMock({ isUserLoggedIn: true }));
      useBaseSearch.mockImplementation(() => useBaseSearchMock({ displayingSearchResults: true }));
      await renderPage();
      expect(screen.getByTestId('search-results')).toBeInTheDocument();
      const headings = screen.getAllByRole('heading', { level: 1 });
      expect(headings).toHaveLength(1);
      expect(headings[0]).toHaveTextContent(learnStrings.learnLabel$());
      expect(headings[0]).toHaveClass('visuallyhidden');
    });
  });

  describe('when fetching channels fails', () => {
    it('clears the loader and reports the error', async () => {
      const error = new Error('Channel list failed');
      useChannels.mockImplementation(() =>
        useChannelsMock({ fetchChannels: jest.fn(() => Promise.reject(error)) }),
      );
      const wrapper = await makeWrapper();
      await flushPromises();
      expect(wrapper.findComponent(KCircularLoader).exists()).toBeFalsy();
      expect(handleApiError).toHaveBeenCalledWith({
        error,
        reloadOnReconnect: true,
        shouldThrow: false,
      });
    });
  });

  describe('channel request', () => {
    const FR_CHANNEL = { id: 'fr-channel', name: 'French channel' };
    const ES_CHANNEL = { id: 'es-channel', name: 'Spanish channel' };
    const ROOT_NODES = [
      { id: 'fr-root', title: 'fr', channel_id: FR_CHANNEL.id },
      { id: 'es-root', title: 'es', channel_id: ES_CHANNEL.id },
    ];
    const deviceDataDefaults = currentDeviceData();
    const setCurrentDeviceDefault = setCurrentDevice.getMockImplementation();
    let fetchChannels;
    let search;

    async function goTo(query, params = {}) {
      await router.replace({ name: PageNames.LIBRARY, params, query }).catch(() => {});
    }

    function renderPage(props = {}) {
      const utils = render(LibraryPage, {
        store: makeStore(),
        router,
        props,
      });
      return flushPromises().then(() => utils);
    }

    beforeEach(async () => {
      jest.clearAllMocks();
      fetchChannels = jest.fn(() => Promise.resolve([CHANNEL]));
      search = jest.fn();
      useChannels.mockImplementation(() => useChannelsMock({ fetchChannels }));
      useBaseSearch.mockImplementation(() =>
        useBaseSearchMock({ displayingSearchResults: false, search }),
      );
      useUser.mockImplementation(() => useUserMock());
      await goTo({ base_languages: 'es' });
    });

    afterEach(() => {
      currentDeviceData.mockReturnValue(deviceDataDefaults);
      setCurrentDevice.mockImplementation(setCurrentDeviceDefault);
    });

    it('sends the base_languages and include_coach_content for a learner', async () => {
      await renderPage();
      expect(fetchChannels).toHaveBeenCalledWith(
        expect.objectContaining({ base_languages: 'es', include_coach_content: false }),
      );
    });

    it('includes coach content for a user with a role', async () => {
      useUser.mockImplementation(() => useUserMock({ isCoach: true }));
      await renderPage();
      expect(fetchChannels).toHaveBeenCalledWith(
        expect.objectContaining({ include_coach_content: true }),
      );
    });

    it('fetches once when the seed replace lands', async () => {
      await goTo({});
      setSeedingBaseLanguages('es');
      try {
        await renderPage();
        await goTo({ base_languages: 'es' });
      } finally {
        setSeedingBaseLanguages(null);
      }
      await flushPromises();
      expect(fetchChannels).toHaveBeenCalledTimes(1);
      expect(fetchChannels).toHaveBeenCalledWith(expect.objectContaining({ base_languages: 'es' }));
    });

    it('fetches again when base_languages changes', async () => {
      await renderPage();
      await goTo({ base_languages: 'fr' });
      await flushPromises();
      expect(fetchChannels).toHaveBeenCalledTimes(2);
      expect(fetchChannels).toHaveBeenLastCalledWith(
        expect.objectContaining({ base_languages: 'fr' }),
      );
    });

    it('keeps the newer language channels when an older response lands last', async () => {
      const es = pending();
      const fr = pending();
      fetchChannels.mockReturnValueOnce(es.promise).mockReturnValueOnce(fr.promise);
      ContentNodeResource.list.mockImplementation(() => Promise.resolve(ROOT_NODES));
      await renderPage();
      await goTo({ base_languages: 'fr' });
      await flushPromises();
      fr.resolve([FR_CHANNEL]);
      await flushPromises();
      es.resolve([ES_CHANNEL]);
      await flushPromises();
      const cards = within(screen.getByTestId('channel-cards'));
      expect(cards.getByRole('heading', { name: FR_CHANNEL.name })).toBeInTheDocument();
      expect(cards.queryByRole('heading', { name: ES_CHANNEL.name })).not.toBeInTheDocument();
    });

    it('keeps the newer language channels when an older root node response lands last', async () => {
      const esRoots = pending();
      fetchChannels.mockResolvedValueOnce([ES_CHANNEL]).mockResolvedValueOnce([FR_CHANNEL]);
      ContentNodeResource.list.mockReturnValueOnce(esRoots.promise).mockResolvedValue(ROOT_NODES);
      await renderPage();
      await goTo({ base_languages: 'fr' });
      await flushPromises();
      esRoots.resolve(ROOT_NODES);
      await flushPromises();
      const cards = within(screen.getByTestId('channel-cards'));
      expect(cards.getByRole('heading', { name: FR_CHANNEL.name })).toBeInTheDocument();
      expect(cards.queryByRole('heading', { name: ES_CHANNEL.name })).not.toBeInTheDocument();
    });

    it('keeps loading the newer language channels when an older request fails', async () => {
      const es = pending();
      const fr = pending();
      fetchChannels.mockReturnValueOnce(es.promise).mockReturnValueOnce(fr.promise);
      await renderPage();
      await goTo({ base_languages: 'fr' });
      await flushPromises();
      es.reject(new Error('Channel list failed'));
      await flushPromises();
      expect(screen.queryByTestId('channels')).not.toBeInTheDocument();
      expect(pageLoading.value).toBe(true);
      fr.resolve([CHANNEL]);
      await flushPromises();
      expect(screen.getByTestId('channels')).toBeInTheDocument();
    });

    it('keeps loading the newer language channels when an older root node request fails', async () => {
      const esRoots = pending();
      const fr = pending();
      fetchChannels
        .mockReturnValueOnce(Promise.resolve([ES_CHANNEL]))
        .mockReturnValueOnce(fr.promise);
      ContentNodeResource.list.mockReturnValueOnce(esRoots.promise);
      await renderPage();
      await goTo({ base_languages: 'fr' });
      await flushPromises();
      esRoots.reject(new Error('Root node list failed'));
      await flushPromises();
      expect(screen.queryByTestId('channels')).not.toBeInTheDocument();
      expect(handleApiError).not.toHaveBeenCalled();
    });

    it('clears the loader and reports the error when the root node request fails', async () => {
      const error = new Error('Root node list failed');
      ContentNodeResource.list.mockReturnValueOnce(Promise.reject(error));
      await renderPage();
      expect(screen.queryByRole('progressbar')).not.toBeInTheDocument();
      expect(handleApiError).toHaveBeenCalledWith({ error, reloadOnReconnect: true });
    });

    it('does not reload a filter-emptied library when a search is cleared', async () => {
      const displayingSearchResults = ref(false);
      useBaseSearch.mockImplementation(() =>
        useBaseSearchMock({ displayingSearchResults, search }),
      );
      fetchChannels.mockResolvedValue([]);
      ContentNodeResource.list.mockResolvedValue([
        { id: 'root', title: 'root', channel_id: CHANNEL_ID },
      ]);
      await renderPage();
      set(displayingSearchResults, true);
      await flushPromises();
      set(displayingSearchResults, false);
      await flushPromises();
      expect(fetchChannels).toHaveBeenCalledTimes(1);
    });

    it('reports a failed request after a search changed the path', async () => {
      const error = new Error('Channel list failed');
      const request = pending();
      fetchChannels.mockReturnValueOnce(request.promise);
      await renderPage();
      await goTo({ base_languages: 'es', keywords: 'X' });
      request.reject(error);
      await flushPromises();
      expect(handleApiError).toHaveBeenCalledWith(expect.objectContaining({ error }));
    });

    it('does not report a failed request after the page unmounts', async () => {
      const request = pending();
      fetchChannels.mockReturnValueOnce(request.promise);
      const { unmount } = await renderPage();
      unmount();
      request.reject(new Error('Channel list failed'));
      await flushPromises();
      expect(handleApiError).not.toHaveBeenCalled();
    });

    it('clears the loader and reports the error when the routed peer fails to load', async () => {
      const error = new Error('Peer unreachable');
      setCurrentDevice.mockImplementationOnce(() => Promise.reject(error));
      await goTo({ base_languages: 'es' }, { deviceId: 'peer-id' });
      await renderPage({ deviceId: 'peer-id' });
      expect(screen.queryByRole('progressbar')).not.toBeInTheDocument();
      expect(handleApiError).toHaveBeenCalledWith({
        error,
        reloadOnReconnect: true,
        shouldThrow: false,
      });
    });

    it("sends every results request for a peer's keyword search to the peer", async () => {
      useBaseSearch.mockImplementation(
        jest.requireActual('kolibri-common/composables/useBaseSearch').default,
      );
      const baseurl = ref(undefined);
      currentDeviceData.mockReturnValue({ baseurl, kolibriVersion: '0.21.0' });
      setCurrentDevice.mockImplementation(id => {
        set(baseurl, 'http://peer');
        return Promise.resolve({ id, base_url: 'http://peer' });
      });
      await goTo({ keywords: 'math' }, { deviceId: 'peer-id' });
      await renderPage({ deviceId: 'peer-id' });
      const resultsRequests = ContentNodeResource.list.mock.calls
        .map(([params]) => params)
        .filter(params => 'question' in params);
      expect(resultsRequests).not.toEqual([]);
      resultsRequests.forEach(params => expect(params.baseurl).toBe('http://peer'));
    });

    it('shows the search results when a search is entered while the channels load', async () => {
      const displayingSearchResults = ref(false);
      useBaseSearch.mockImplementation(() =>
        useBaseSearchMock({ displayingSearchResults, search }),
      );
      const roots = pending();
      ContentNodeResource.list.mockReturnValueOnce(roots.promise);
      await renderPage();
      await goTo({ base_languages: 'es', keywords: 'X' });
      set(displayingSearchResults, true);
      roots.resolve([{ id: 'test', title: 'test', channel_id: CHANNEL_ID }]);
      await flushPromises();
      expect(screen.queryByRole('progressbar')).not.toBeInTheDocument();
      expect(screen.getByTestId('search-results')).toBeInTheDocument();
    });

    it('lists the current language channels when a search started under another language is cleared', async () => {
      const displayingSearchResults = ref(false);
      useBaseSearch.mockImplementation(() =>
        useBaseSearchMock({ displayingSearchResults, search }),
      );
      fetchChannels.mockImplementation(params =>
        Promise.resolve(params.base_languages === 'es' ? [ES_CHANNEL] : [FR_CHANNEL]),
      );
      ContentNodeResource.list.mockImplementation(() => Promise.resolve(ROOT_NODES));
      await renderPage();
      set(displayingSearchResults, true);
      await goTo({ base_languages: 'es', categories: 'X' });
      await goTo({ base_languages: 'fr', categories: 'X' });
      await flushPromises();
      set(displayingSearchResults, false);
      await goTo({ base_languages: 'fr' });
      await flushPromises();
      const cards = within(screen.getByTestId('channel-cards'));
      expect(cards.getByRole('heading', { name: FR_CHANNEL.name })).toBeInTheDocument();
      expect(cards.queryByRole('heading', { name: ES_CHANNEL.name })).not.toBeInTheDocument();
    });

    it('does not fetch channels again when a later search is cleared', async () => {
      const displayingSearchResults = ref(false);
      useBaseSearch.mockImplementation(() =>
        useBaseSearchMock({ displayingSearchResults, search }),
      );
      ContentNodeResource.list.mockImplementation(() =>
        Promise.resolve([{ id: 'root', title: 'root', channel_id: CHANNEL_ID }]),
      );
      await renderPage();
      set(displayingSearchResults, true);
      await goTo({ base_languages: 'fr', keywords: 'X' });
      await flushPromises();
      set(displayingSearchResults, false);
      await goTo({ base_languages: 'fr' });
      await flushPromises();
      const fetchCount = fetchChannels.mock.calls.length;
      set(displayingSearchResults, true);
      await flushPromises();
      set(displayingSearchResults, false);
      await flushPromises();
      expect(fetchChannels).toHaveBeenCalledTimes(fetchCount);
    });

    it('fetches channels once when one navigation clears the search and changes the language', async () => {
      const displayingSearchResults = ref(true);
      useBaseSearch.mockImplementation(() =>
        useBaseSearchMock({ displayingSearchResults, search }),
      );
      await goTo({ base_languages: 'de', keywords: 'X' });
      await renderPage();
      set(displayingSearchResults, false);
      await goTo({ base_languages: 'fr' });
      await flushPromises();
      expect(fetchChannels.mock.calls.map(([params]) => params.base_languages)).toEqual([
        'de',
        'fr',
      ]);
    });

    it('keeps the search results without fetching channels when the language changes during a search', async () => {
      const displayingSearchResults = ref(false);
      useBaseSearch.mockImplementation(() =>
        useBaseSearchMock({ displayingSearchResults, search }),
      );
      await renderPage();
      fetchChannels.mockReturnValue(new Promise(() => {}));
      set(displayingSearchResults, true);
      await goTo({ base_languages: 'es', keywords: 'X' });
      await goTo({ base_languages: 'fr', keywords: 'X' });
      await flushPromises();
      expect(fetchChannels).toHaveBeenCalledTimes(1);
      expect(screen.queryByRole('progressbar')).not.toBeInTheDocument();
      expect(screen.getByTestId('search-results')).toBeInTheDocument();
      expect(screen.getByTestId('horizontal-filter-pills')).toBeInTheDocument();
    });

    it('lists the current language channels when the language changes during a search while the channels load', async () => {
      const displayingSearchResults = ref(false);
      useBaseSearch.mockImplementation(() =>
        useBaseSearchMock({ displayingSearchResults, search }),
      );
      fetchChannels.mockImplementation(params =>
        Promise.resolve(params.base_languages === 'es' ? [ES_CHANNEL] : [FR_CHANNEL]),
      );
      const esRoots = pending();
      ContentNodeResource.list.mockReturnValueOnce(esRoots.promise).mockResolvedValue(ROOT_NODES);
      await renderPage();
      set(displayingSearchResults, true);
      await goTo({ base_languages: 'fr', keywords: 'X' });
      await flushPromises();
      esRoots.resolve(ROOT_NODES);
      await flushPromises();
      set(displayingSearchResults, false);
      await goTo({ base_languages: 'fr' });
      await flushPromises();
      const cards = within(screen.getByTestId('channel-cards'));
      expect(cards.getByRole('heading', { name: FR_CHANNEL.name })).toBeInTheDocument();
      expect(cards.queryByRole('heading', { name: ES_CHANNEL.name })).not.toBeInTheDocument();
    });

    it("lists the current language channels when a search starts while a language change's channels load", async () => {
      const displayingSearchResults = ref(false);
      useBaseSearch.mockImplementation(() =>
        useBaseSearchMock({ displayingSearchResults, search }),
      );
      const fr = pending();
      fetchChannels
        .mockResolvedValueOnce([ES_CHANNEL])
        .mockReturnValueOnce(fr.promise)
        .mockResolvedValue([FR_CHANNEL]);
      ContentNodeResource.list.mockImplementation(() => Promise.resolve(ROOT_NODES));
      await renderPage();
      await goTo({ base_languages: 'fr' });
      set(displayingSearchResults, true);
      await goTo({ base_languages: 'fr', keywords: 'X' });
      fr.resolve([FR_CHANNEL]);
      await flushPromises();
      set(displayingSearchResults, false);
      await goTo({ base_languages: 'fr' });
      await flushPromises();
      const cards = within(screen.getByTestId('channel-cards'));
      expect(cards.getByRole('heading', { name: FR_CHANNEL.name })).toBeInTheDocument();
      expect(cards.queryByRole('heading', { name: ES_CHANNEL.name })).not.toBeInTheDocument();
    });

    it('fetches channels again when the language changes on a peer at 0.21 or later', async () => {
      mockPeer();
      await goTo({ base_languages: 'es' }, { deviceId: 'peer-id' });
      await renderPage({ deviceId: 'peer-id' });
      await goTo({ base_languages: 'fr' }, { deviceId: 'peer-id' });
      await flushPromises();
      expect(fetchChannels).toHaveBeenCalledTimes(2);
      expect(fetchChannels).toHaveBeenLastCalledWith(
        expect.objectContaining({ base_languages: 'fr' }),
      );
    });

    it('does not fetch channels again when the language changes on a peer older than 0.21', async () => {
      mockPeer('0.20.0');
      await goTo({ base_languages: 'es' }, { deviceId: 'peer-id' });
      await renderPage({ deviceId: 'peer-id' });
      await goTo({ base_languages: 'fr' }, { deviceId: 'peer-id' });
      await flushPromises();
      expect(fetchChannels).toHaveBeenCalledTimes(1);
      expect(fetchChannels).toHaveBeenCalledWith(
        expect.not.objectContaining({ base_languages: expect.anything() }),
      );
      expect(screen.getByTestId('channel-cards')).toBeInTheDocument();
    });
  });

  describe('when the language filter empties the channel list', () => {
    const PEER_ID = 'peer-id';
    const USER_ID = 'user-1';
    const SPANISH_AUTONYM = 'Español';
    const ROOT_NODE = { id: 'root', title: 'root', channel_id: CHANNEL_ID };
    const deviceDataDefaults = currentDeviceData();
    const setCurrentDeviceDefault = setCurrentDevice.getMockImplementation();
    const viewRouter = new VueRouter({
      routes: [
        {
          path: '/library/:deviceId?',
          name: PageNames.LIBRARY,
          component: LibraryPage,
          props: true,
        },
      ],
    });
    let fetchChannels;

    async function goTo(query, params = {}) {
      await viewRouter.replace({ name: PageNames.LIBRARY, params, query }).catch(() => {});
    }

    async function renderPage(state) {
      render({ render: h => h('router-view') }, { store: makeStore(state), router: viewRouter });
      await flushPromises();
    }

    async function routeToPeer() {
      mockPeer();
      await goTo({ base_languages: 'es' }, { deviceId: PEER_ID });
      await renderPage();
    }

    function showAllLanguagesButton() {
      return screen.queryByRole('button', {
        name: languageFilterEmptyMessageStrings.showAllLanguagesAction$(),
      });
    }

    beforeEach(async () => {
      jest.clearAllMocks();
      document.title = '';
      fetchChannels = jest.fn(params => Promise.resolve(params.base_languages ? [] : [CHANNEL]));
      useChannels.mockImplementation(() => useChannelsMock({ fetchChannels }));
      useBaseSearch.mockImplementation(() => useBaseSearchMock({ displayingSearchResults: false }));
      useUser.mockImplementation(() => useUserMock());
      useDevices.mockImplementation(() => useDevicesMock());
      usePinnedDevices.mockImplementation(() => usePinnedDevicesMock());
      ContentNodeResource.list.mockImplementation(() => Promise.resolve([ROOT_NODE]));
      await goTo({ base_languages: 'es' });
    });

    afterEach(() => {
      currentDeviceData.mockReturnValue(deviceDataDefaults);
      setCurrentDevice.mockImplementation(setCurrentDeviceDefault);
    });

    it('offers to show all languages in place of the empty library', async () => {
      await renderPage();
      expect(showAllLanguagesButton()).toBeInTheDocument();
      const headings = screen.getAllByRole('heading', { level: 1 });
      expect(headings).toHaveLength(1);
      expect(headings[0]).toHaveTextContent(coreStrings.yourLibrary$());
      expect(document.title).toBe(`${learnStrings.learnLabel$()} - ${coreStrings.kolibriLabel$()}`);
      expect(fetchChannels).toHaveBeenCalledTimes(1);
    });

    it('keeps the search bar and filter pills on the local library', async () => {
      await renderPage();
      expect(showAllLanguagesButton()).toBeInTheDocument();
      expect(screen.getByRole('combobox')).toBeInTheDocument();
      expect(screen.getByTestId('horizontal-filter-pills')).toBeInTheDocument();
    });

    it('shows the empty library page when the library is empty without the filter', async () => {
      ContentNodeResource.list.mockImplementation(() => Promise.resolve([]));
      await renderPage();
      expect(document.title).toBe(
        `${pageTitleStrings.documentTitle$()} - ${coreStrings.kolibriLabel$()}`,
      );
      expect(showAllLanguagesButton()).not.toBeInTheDocument();
    });

    it('shows the empty library page when no language filter is applied', async () => {
      await goTo({ base_languages: '' });
      fetchChannels.mockImplementation(() => Promise.resolve([]));
      await renderPage();
      expect(document.title).toBe(
        `${pageTitleStrings.documentTitle$()} - ${coreStrings.kolibriLabel$()}`,
      );
      expect(showAllLanguagesButton()).not.toBeInTheDocument();
    });

    describe('on the peer previews of an empty local library', () => {
      function expectEmptyLibraryPage() {
        expect(screen.queryByTestId('nothing-in-lib-label')).not.toBeInTheDocument();
        expect(document.title).toBe(
          `${pageTitleStrings.documentTitle$()} - ${coreStrings.kolibriLabel$()}`,
        );
      }

      beforeEach(() => {
        fetchChannels.mockImplementation(() => Promise.resolve([]));
        ContentNodeResource.list.mockImplementation(() => Promise.resolve([]));
        useUser.mockImplementation(() =>
          useUserMock({ isUserLoggedIn: true, currentUserId: USER_ID }),
        );
      });

      it('points to the libraries around the user until the peer that the filter hid leaves', async () => {
        const isLanguageFilterEmpty = ref(true);
        useDevices.mockImplementation(() => useDevicesMock({ isLanguageFilterEmpty }));
        await renderPage();
        expect(showAllLanguagesButton()).toBeInTheDocument();
        expect(screen.getByTestId('no-other')).not.toBeVisible();
        expect(screen.getByTestId('nothing-in-lib-label')).toBeInTheDocument();
        isLanguageFilterEmpty.value = false;
        await flushPromises();
        expectEmptyLibraryPage();
      });

      describe('after a peer with channels has answered', () => {
        const isLoadingChannels = ref(false);

        function expectYourLibrary() {
          expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(
            coreStrings.yourLibrary$(),
          );
          expect(screen.getByTestId('nothing-in-lib-label')).toBeInTheDocument();
          expect(document.title).toBe(
            `${learnStrings.learnLabel$()} - ${coreStrings.kolibriLabel$()}`,
          );
        }

        beforeEach(async () => {
          useDevices.mockImplementation(() =>
            useDevicesMock({
              networkDevicesWithChannels: ref([{ id: PEER_ID, instance_id: PEER_ID }]),
              deviceChannelsMap: ref({ [PEER_ID]: [CHANNEL] }),
            }),
          );
          await renderPage();
          expectYourLibrary();
          isLoadingChannels.value = true;
          useDevices.mockImplementation(() => useDevicesMock({ isLoadingChannels }));
        });

        it('keeps "Your library" while the peers reload after a language change', async () => {
          await goTo({ base_languages: 'fr' });
          await flushPromises();
          expectYourLibrary();
        });

        it('keeps "Your library" while the peers reload on return from a peer\'s library', async () => {
          fetchChannels.mockImplementation(({ baseurl }) =>
            Promise.resolve(baseurl ? [CHANNEL] : []),
          );
          ContentNodeResource.list.mockImplementation(({ baseurl }) =>
            Promise.resolve(baseurl ? [ROOT_NODE] : []),
          );
          mockPeer();
          await goTo({ base_languages: 'es' }, { deviceId: PEER_ID });
          await flushPromises();
          expect(screen.queryByTestId('other-libraries')).not.toBeInTheDocument();
          await goTo({ base_languages: 'es' });
          await flushPromises();
          expect(screen.getByTestId('other-libraries')).toBeInTheDocument();
          expectYourLibrary();
        });

        it('shows the empty library page once the reloaded peers have no channels', async () => {
          await goTo({ base_languages: 'fr' });
          await flushPromises();
          isLoadingChannels.value = false;
          await flushPromises();
          expectEmptyLibraryPage();
        });
      });

      it('shows the empty library page when no peer is reachable', async () => {
        await renderPage();
        expect(showAllLanguagesButton()).not.toBeInTheDocument();
        expectEmptyLibraryPage();
      });

      it('shows the empty library page when no peer has channels once the filter is removed', async () => {
        useDevices.mockImplementation(() =>
          useDevicesMock({
            isLanguageFilterEmpty: Boolean(viewRouter.currentRoute.query.base_languages),
          }),
        );
        await renderPage();
        await userEvent.click(showAllLanguagesButton());
        await flushPromises();
        expect(viewRouter.currentRoute.query.base_languages).toBe('');
        expect(mockLockrStore[`languagePreference_${USER_ID}`]).toBe('');
        expect(showAllLanguagesButton()).not.toBeInTheDocument();
        expectEmptyLibraryPage();
        expect(screen.getByRole('main')).toHaveFocus();
      });
    });

    it("offers to show all languages on a peer's library without redirecting", async () => {
      await routeToPeer();
      expect(showAllLanguagesButton()).toBeInTheDocument();
      expect(viewRouter.currentRoute.params.deviceId).toBe(PEER_ID);
    });

    it("redirects to the local library when a peer's library is empty without the filter", async () => {
      ContentNodeResource.list.mockImplementation(() => Promise.resolve([]));
      await routeToPeer();
      expect(viewRouter.currentRoute.name).toBe(PageNames.LIBRARY);
      expect(viewRouter.currentRoute.params.deviceId).toBeUndefined();
    });

    it("stays on the current peer when an earlier peer's empty channel list lands last", async () => {
      const peerA = pending();
      fetchChannels
        .mockReturnValueOnce(peerA.promise)
        .mockReturnValueOnce(Promise.resolve([CHANNEL]));
      mockPeer();
      await goTo({ base_languages: '' }, { deviceId: 'peer-a' });
      await renderPage();
      await goTo({ base_languages: '' }, { deviceId: 'peer-b' });
      await flushPromises();
      peerA.resolve([]);
      await flushPromises();
      expect(viewRouter.currentRoute.params.deviceId).toBe('peer-b');
    });

    it('does not request the channels of an earlier peer whose lookup lands last', async () => {
      const peerA = pending();
      fetchChannels.mockImplementation(() => Promise.resolve([CHANNEL]));
      mockPeer();
      setCurrentDevice.mockReturnValueOnce(peerA.promise);
      await goTo({ base_languages: 'es' }, { deviceId: 'peer-a' });
      await renderPage();
      await goTo({ base_languages: 'es' }, { deviceId: 'peer-b' });
      await flushPromises();
      fetchChannels.mockClear();
      peerA.resolve({ id: 'peer-a', base_url: 'http://peer-a' });
      await flushPromises();
      expect(fetchChannels).not.toHaveBeenCalled();
      expect(screen.getByTestId('channel-cards')).toBeInTheDocument();
    });

    it("stays on the current peer's library when an earlier peer fails to load last", async () => {
      const peerA = pending();
      fetchChannels.mockImplementation(() => Promise.resolve([CHANNEL]));
      mockPeer();
      setCurrentDevice.mockReturnValueOnce(peerA.promise);
      await goTo({ base_languages: 'es' }, { deviceId: 'peer-a' });
      await renderPage();
      await goTo({ base_languages: 'es' }, { deviceId: 'peer-b' });
      await flushPromises();
      peerA.reject(new Error('Peer unreachable'));
      await flushPromises();
      expect(handleApiError).not.toHaveBeenCalled();
      expect(viewRouter.currentRoute.params.deviceId).toBe('peer-b');
      expect(screen.getByTestId('channel-cards')).toBeInTheDocument();
    });

    it('reloads the library when the preferred languages are changed', async () => {
      await renderPage();
      await userEvent.click(
        screen.getByRole('button', {
          name: languagePreferenceChipStrings.selectedLanguagesLabel$({
            languages: SPANISH_AUTONYM,
          }),
        }),
      );
      const modal = within(screen.getByRole('dialog'));
      await userEvent.click(modal.getByRole('checkbox', { name: SPANISH_AUTONYM }));
      await userEvent.click(modal.getByRole('button', { name: coreStrings.continueAction$() }));
      await flushPromises();
      expect(fetchChannels).toHaveBeenCalledTimes(2);
      const cards = within(screen.getByTestId('channel-cards'));
      expect(cards.getByRole('heading', { name: CHANNEL.name })).toBeInTheDocument();
    });

    it('holds the welcome modal back while the language modal is open', async () => {
      let finishLoading;
      fetchChannels.mockReturnValue(
        new Promise(resolve => {
          finishLoading = () => resolve([CHANNEL]);
        }),
      );
      await renderPage({ welcomeModalVisible: true });
      await userEvent.click(
        screen.getByRole('button', {
          name: languagePreferenceChipStrings.selectedLanguagesLabel$({
            languages: SPANISH_AUTONYM,
          }),
        }),
      );
      finishLoading();
      await flushPromises();
      expect(screen.queryByTestId('post-setup-modals')).not.toBeInTheDocument();
      const modal = within(screen.getByRole('dialog'));
      await userEvent.click(modal.getByRole('button', { name: coreStrings.cancelAction$() }));
      expect(screen.getByTestId('post-setup-modals')).toBeInTheDocument();
    });

    it('lists every channel and stores the choice when "Show all languages" is activated', async () => {
      useUser.mockImplementation(() =>
        useUserMock({ isUserLoggedIn: true, currentUserId: USER_ID }),
      );
      await renderPage();
      await userEvent.click(showAllLanguagesButton());
      await flushPromises();
      expect(viewRouter.currentRoute.query.base_languages).toBe('');
      expect(mockLockrStore[`languagePreference_${USER_ID}`]).toBe('');
      expect(fetchChannels).toHaveBeenLastCalledWith(
        expect.not.objectContaining({ base_languages: expect.anything() }),
      );
      expect(showAllLanguagesButton()).not.toBeInTheDocument();
      const cards = within(screen.getByTestId('channel-cards'));
      expect(cards.getByRole('heading', { name: CHANNEL.name })).toBeInTheDocument();
      expect(screen.getByRole('combobox')).toHaveFocus();
    });
  });
});
