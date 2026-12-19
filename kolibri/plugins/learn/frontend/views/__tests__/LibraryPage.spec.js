import { nextTick } from 'vue';
import { mount, shallowMount, createLocalVue, enableAutoDestroy } from '@vue/test-utils';
import { fireEvent, render, screen, within } from '@testing-library/vue';
import flushPromises from 'flush-promises';
import Vuex, { Store } from 'vuex';
import VueRouter from 'vue-router';
import KCircularLoader from 'kolibri-design-system/lib/loaders/KCircularLoader';
import useKResponsiveWindow from 'kolibri-design-system/lib/composables/useKResponsiveWindow';
import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
import { coreString, coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { handleApiError } from 'kolibri/utils/appError';
import { crossComponentTranslator } from 'kolibri/utils/i18n';
import { searchAndFilterStrings } from 'kolibri-common/strings/searchAndFilterStrings';
import pluginData from 'kolibri-plugin-data';
import client from 'kolibri/client';
import urls from 'kolibri/urls';
// eslint-disable-next-line import-x/named
import useUser, { useUserMock } from 'kolibri/composables/useUser';
/* eslint-disable import-x/named */
import useBaseSearch, {
  injectBaseSearch,
  useBaseSearchMock,
} from 'kolibri-common/composables/useBaseSearch';
import useChannels, { useChannelsMock } from 'kolibri-common/composables/useChannels';
import WelcomeModal from '../../../../device/frontend/views/WelcomeModal';
/* eslint-enable import-x/named */
import { PageNames } from '../../constants';
import { learnStrings } from '../commonLearnStrings';
import { pageTitleStrings } from '../LibraryPage/NoResourcePage';
import LibraryPage from '../LibraryPage';
import SearchFiltersSidePanel from '../SearchFiltersSidePanel';
import OtherLibraries from '../LibraryPage/OtherLibraries';
import MeteredConnectionNotificationModal from '../LibraryPage/MeteredConnectionNotificationModal';
/* eslint-disable import-x/named */
import usePinnedDevices, { usePinnedDevicesMock } from '../../composables/usePinnedDevices';
import useDevices, { useDevicesMock } from '../../composables/useDevices';
/* eslint-enable import-x/named */

jest.mock('kolibri/utils/appError');

const localVue = createLocalVue();
localVue.use(Vuex);
localVue.use(VueRouter);
const router = new VueRouter({
  routes: [
    {
      path: '/',
      name: PageNames.TOPICS_TOPIC,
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
jest.mock('../../composables/useDevices');
jest.mock('../../composables/useLearnerResources');
jest.mock('kolibri-common/composables/useLearningActivities');
jest.mock('../../composables/useContentLink');
jest.mock('../../composables/usePinnedDevices');
jest.mock('kolibri-common/composables/usePageLoading');
jest.mock('kolibri-common/composables/useBaseSearch');
jest.mock('kolibri/composables/useUser');
jest.mock('kolibri/composables/useTotalProgress');
jest.mock('kolibri-common/utils/samePageCheckGenerator', () => jest.fn(() => () => true));
jest.mock('kolibri-design-system/lib/composables/useKResponsiveWindow');
jest.mock('kolibri-common/apiResources/ContentNodeResource');
jest.mock('kolibri/urls');
jest.mock('kolibri-plugin-data', () => ({ __esModule: true, default: {} }));
jest.mock('kolibri/client');

function makeStore() {
  return new Store({
    state: { core: {}, welcomeModalVisible: false },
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

const RESULT = {
  id: 'result-id',
  title: 'Result title',
  is_leaf: true,
  channel_id: CHANNEL_ID,
  ancestors: [],
  learning_activities: [],
  accessibility_labels: [],
  learner_needs: [],
};

async function openFiltersPanel() {
  const allFilters = searchAndFilterStrings.allFilters$();
  await fireEvent.click(screen.getByRole('button', { name: allFilters }));
  return screen.getByRole('dialog', { name: allFilters });
}

async function openInformationPanel() {
  await fireEvent.click(screen.getByRole('button', { name: coreStrings.viewInformation$() }));
  return screen.getByRole('dialog', { name: RESULT.title });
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
      await wrapper.setData({ isLoadingNetworkLibraries: false });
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

  describe.each([
    { panel: 'filters', openPanel: openFiltersPanel },
    { panel: 'information', openPanel: openInformationPanel },
  ])('with the $panel side panel open', ({ openPanel }) => {
    const injectBaseSearchDefault = injectBaseSearch.getMockImplementation();

    beforeEach(() => {
      injectBaseSearch.mockImplementation(() => ({
        ...injectBaseSearchDefault(),
        searchableLabels: null,
      }));
      useBaseSearch.mockImplementation(() =>
        useBaseSearchMock({ displayingSearchResults: true, results: [RESULT] }),
      );
      ContentNodeResource.fetchRecommendationsFor.mockResolvedValue([]);
      ContentNodeResource.list.mockResolvedValue([
        { id: 'test', title: 'test', channel_id: CHANNEL_ID, ancestors: [CHANNEL] },
      ]);
    });

    afterEach(() => {
      injectBaseSearch.mockImplementation(injectBaseSearchDefault);
      delete pluginData.canCheckMeteredConnection;
      client.__reset();
      urls.__setUrl('test');
    });

    async function closePanel(panel) {
      await fireEvent.click(
        within(panel).getByRole('button', { name: coreStrings.closeAction$() }),
      );
    }

    it('holds the welcome modal until the panel closes', async () => {
      useUser.mockImplementation(() => useUserMock({ isUserLoggedIn: true }));
      const store = makeStore();
      render(LibraryPage, { store, router });
      await flushPromises();
      const panel = await openPanel();

      store.state.welcomeModalVisible = true;
      await nextTick();
      const welcomeTitle = crossComponentTranslator(WelcomeModal).$tr('welcomeModalHeader');
      expect(screen.queryByRole('dialog', { name: welcomeTitle })).not.toBeInTheDocument();

      await closePanel(panel);
      expect(screen.getByRole('dialog', { name: welcomeTitle })).toBeInTheDocument();
    });

    it('keeps the metered connection check across panel open and close', async () => {
      pluginData.canCheckMeteredConnection = true;
      urls.__echoUrls();
      client.mockImplementation(() => new Promise(() => {}));
      const meteredChecks = () =>
        client.mock.calls.filter(([{ url }]) => url === '/kolibri:core:check_metered_connection')
          .length;
      useUser.mockImplementation(() => useUserMock({ isUserLoggedIn: true, isSuperuser: true }));
      render(LibraryPage, { store: makeStore(), router });
      await flushPromises();
      const checks = meteredChecks();
      expect(checks).toBeGreaterThan(0);

      await closePanel(await openPanel());

      expect(meteredChecks()).toBe(checks);
    });

    it('holds the metered connection modal until the panel closes', async () => {
      pluginData.canCheckMeteredConnection = true;
      urls.__echoUrls();
      let releaseRequests;
      const requestsReleased = new Promise(resolve => (releaseRequests = resolve));
      client.mockImplementation(({ url }) =>
        requestsReleased.then(() => ({
          data:
            url === '/kolibri:core:check_metered_connection'
              ? true
              : { extra_settings: { allow_download_on_metered_connection: false } },
        })),
      );
      useUser.mockImplementation(() => useUserMock({ isUserLoggedIn: true, isSuperuser: true }));
      render(LibraryPage, { store: makeStore(), router });
      await flushPromises();
      const panel = await openPanel();

      releaseRequests();
      await flushPromises();
      const meteredTitle = crossComponentTranslator(MeteredConnectionNotificationModal).$tr(
        'modalTitle',
      );
      expect(screen.queryByRole('dialog', { name: meteredTitle })).not.toBeInTheDocument();

      await closePanel(panel);
      expect(screen.getByRole('dialog', { name: meteredTitle })).toBeInTheDocument();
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
});
