import { createLocalVue, mount, shallowMount } from '@vue/test-utils';
import { render, screen } from '@testing-library/vue';
import userEvent from '@testing-library/user-event';
import flushPromises from 'flush-promises';
import Vuex, { Store } from 'vuex';
import VueRouter from 'vue-router';
import ExploreLibrariesPage from '../ExploreLibrariesPage';
import { PageNames } from '../../constants';
import usePinnedDevices from '../../composables/usePinnedDevices';
// eslint-disable-next-line import-x/named
import useDevices, { useDevicesMock } from '../../composables/useDevices';
import { languageFilterEmptyMessageStrings } from '../LanguageFilterEmptyMessage';

const localVue = createLocalVue();
localVue.use(Vuex);
localVue.use(VueRouter);

jest.mock('../../composables/useCardLayoutSpan');
jest.mock('kolibri-common/composables/useChannels');
jest.mock('../../composables/currentDeviceData');
jest.mock('../../composables/useDevices');
jest.mock('../../composables/useContentLink');
jest.mock('../../composables/usePinnedDevices');

const router = new VueRouter({
  routes: [{ path: '/explore_libraries', name: PageNames.EXPLORE_LIBRARIES }],
});

function makeWrapper({ getters, options, fullMount = false } = {}) {
  const store = new Store({
    state: { core: { loading: false } },
    getters: {
      ...getters,
    },
  });
  if (fullMount) {
    return mount(ExploreLibrariesPage, { store, localVue, router, ...options });
  } else {
    return shallowMount(ExploreLibrariesPage, { store, localVue, router, ...options });
  }
}

describe('ExploreLibrariesPage', () => {
  let wrapper;

  const translations = {
    allLibraries: 'All Libraries',
    showingLibraries: 'Showing',
  };
  const options = {
    computed: {
      areMoreDevicesAvailable: jest.fn(() => true),
      displayShowMoreButton: jest.fn(() => true),
      pageHeaderStyle: jest.fn(),
    },
    $trs: translations,
  };
  beforeEach(() => {
    usePinnedDevices.mockImplementation(() => ({
      pinnedDevicesExist: false,
      displayShowButton: true,
      fetchPinsForUser: jest.fn(() => Promise.resolve([])),
      unpinnedDevices: [],
      pinnedDevices: [],
    }));
    wrapper = makeWrapper({
      options,
    });
  });

  it('renders without errors', () => {
    expect(wrapper.exists()).toBe(true);
  });

  it('renders the page header correctly', () => {
    const pageHeader = wrapper.find('[data-testid="page-header"]');
    expect(pageHeader.exists()).toBe(true);
    expect(pageHeader.text()).toContain(translations.allLibraries);
    expect(pageHeader.text()).toContain(translations.showingLibraries);
  });

  it('show more libraries section if pinned devices exist', () => {
    usePinnedDevices.mockImplementation(() => ({
      pinnedDevicesExist: true,
      displayShowButton: true,
      fetchPinsForUser: jest.fn(() => Promise.resolve([])),
      unpinnedDevices: [],
      pinnedDevices: [],
    }));
    wrapper = makeWrapper({
      options,
    });
    const moreLibraries = wrapper.find('[data-testid="more-libraries"]');
    expect(moreLibraries.element).toBeTruthy();
    expect(moreLibraries.text()).toContain('More');
    const showButton = wrapper.find('[data-testid="show-button"]');
    expect(showButton.element).toBeTruthy();
  });

  it('loads more devices when show more button is clicked', async () => {
    const showMoreButton = wrapper.find('[data-testid="show-more-button"]');
    showMoreButton.trigger('click');
    await wrapper.vm.$nextTick();
    const libraryItems = wrapper.findAllComponents({ name: 'LibraryItem' });
    expect(libraryItems.length).toEqual(0);
  });

  describe('when no peer has channels to list', () => {
    function renderPage(devices) {
      useDevices.mockImplementation(() => useDevicesMock(devices));
      render(ExploreLibrariesPage, { store: new Store({}), router });
      return flushPromises();
    }

    function showAllLanguagesButton() {
      return screen.queryByRole('button', {
        name: languageFilterEmptyMessageStrings.showAllLanguagesAction$(),
      });
    }

    beforeEach(() =>
      router
        .replace({ name: PageNames.EXPLORE_LIBRARIES, query: { base_languages: 'es' } })
        .catch(() => {}),
    );

    afterEach(() => {
      useDevices.mockImplementation(() => useDevicesMock());
    });

    it('removes the language filter and focuses the heading when the filter hid the peers', async () => {
      await renderPage({ isLanguageFilterEmpty: true });
      await userEvent.click(showAllLanguagesButton());
      await flushPromises();
      expect(router.currentRoute.query.base_languages).toBe('');
      expect(screen.getByRole('heading', { level: 1 })).toHaveFocus();
    });

    it('offers no language action when no peer is reachable', async () => {
      await renderPage();
      expect(showAllLanguagesButton()).not.toBeInTheDocument();
    });
  });

  // Add more tests as needed for other functionality in the component
});
