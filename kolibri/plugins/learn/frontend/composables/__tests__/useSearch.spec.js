import { defineComponent, h, reactive, ref } from 'vue';
import { set } from '@vueuse/core';
import { render } from '@testing-library/vue';
import flushPromises from 'flush-promises';
import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
import { NetworkLocationResource } from 'kolibri-common/apiResources/NetworkLocationResource';
import { setCurrentDevice } from '../useDevices';
import useSearch from '../useSearch';

const PEER_ID = 'peer-instance-id';
const PEER_URL = 'http://peer';

const mockStore = {};
jest.mock('lockr', () => ({
  get: jest.fn((key, missing) => (key in mockStore ? mockStore[key] : missing)),
  set: jest.fn((key, value) => {
    mockStore[key] = value;
  }),
}));

jest.mock('kolibri-plugin-data', () => ({
  __esModule: true,
  default: {},
}));

jest.mock('kolibri/composables/useUser', () => {
  const { useUserMock } = jest.requireActual('kolibri/composables/__mocks__/useUser');
  return {
    __esModule: true,
    default: () => useUserMock({ isUserLoggedIn: true, currentUserId: 'user-1' }),
  };
});

jest.mock('kolibri-common/apiResources/NetworkLocationResource', () => ({
  NetworkLocationResource: { retrieve: jest.fn(), list: jest.fn() },
}));

jest.mock('kolibri-design-system/lib/composables/useKLiveRegion', () => ({
  __esModule: true,
  default: jest.fn(() => ({
    sendPoliteMessage: jest.fn(),
    sendAssertiveMessage: jest.fn(),
  })),
}));

jest.mock('../useContentNodeProgress');

const mockRoute = reactive({ name: 'LIBRARY', params: {}, query: {} });
jest.mock('vue-router/composables', () => ({
  useRoute: () => mockRoute,
  useRouter: () => ({ push: jest.fn(() => Promise.resolve()), replace: jest.fn() }),
}));

function setRoute({ params = {}, query = {} } = {}) {
  mockRoute.params = params;
  mockRoute.query = query;
}

function searchRequests() {
  return ContentNodeResource.list.mock.calls
    .map(([params]) => params)
    .filter(params => 'include_coach_content' in params);
}

function renderSearch(descendant) {
  let api;
  render(
    defineComponent({
      setup() {
        api = useSearch(descendant);
        return () => h('div');
      },
    }),
  );
  return api;
}

describe('useSearch', () => {
  beforeEach(async () => {
    Object.keys(mockStore).forEach(key => delete mockStore[key]);
    mockStore['languagePreference_user-1'] = 'es';
    jest.clearAllMocks();
    ContentNodeResource.list = jest.fn(() => Promise.resolve({ labels: {} }));
    NetworkLocationResource.retrieve.mockResolvedValue({
      instance_id: PEER_ID,
      kolibri_version: '0.21.0',
      base_url: PEER_URL,
    });
    setRoute();
  });

  it("searches with the route's base_languages on setup and again when it changes", async () => {
    setRoute({ query: { keywords: 'math', base_languages: 'es' } });
    renderSearch();
    setRoute({ query: { keywords: 'math', base_languages: 'fr' } });
    await flushPromises();
    expect(searchRequests()).toEqual([
      expect.objectContaining({ question: 'math', base_languages: 'es' }),
      expect.objectContaining({ question: 'math', base_languages: 'fr' }),
    ]);
  });

  it('sends nothing when the route is replaced with an equal base_languages', async () => {
    setRoute({ query: { keywords: 'math' } });
    renderSearch();
    ContentNodeResource.list.mockClear();
    setRoute({ query: { keywords: 'math', base_languages: 'es' } });
    await flushPromises();
    expect(searchRequests()).toEqual([]);
  });

  it('searches the peer once its device loads', async () => {
    setRoute({ params: { deviceId: PEER_ID }, query: { keywords: 'math' } });
    renderSearch();
    await setCurrentDevice(PEER_ID);
    await flushPromises();
    expect(searchRequests()).toEqual([
      expect.objectContaining({ question: 'math', baseurl: PEER_URL, base_languages: 'es' }),
    ]);
  });

  it('searches a pre-0.21 peer once its device loads', async () => {
    NetworkLocationResource.retrieve.mockResolvedValue({
      instance_id: 'old-peer',
      kolibri_version: '0.20.0',
      base_url: PEER_URL,
    });
    setRoute({ params: { deviceId: 'old-peer' }, query: { keywords: 'math' } });
    renderSearch();
    await setCurrentDevice('old-peer');
    await flushPromises();
    const requests = searchRequests();
    expect(requests).toEqual([expect.objectContaining({ question: 'math', baseurl: PEER_URL })]);
    expect(requests[0]).not.toHaveProperty('base_languages');
  });

  it('sends nothing when the route moves to a peer that has not loaded', async () => {
    setRoute({ query: { keywords: 'math' } });
    renderSearch();
    ContentNodeResource.list.mockClear();
    setRoute({ params: { deviceId: 'unloaded-peer' }, query: { keywords: 'math' } });
    await flushPromises();
    expect(searchRequests()).toEqual([]);
  });

  it('sends nothing on a scope change before the descendant loads', async () => {
    setRoute({ query: { keywords: 'math', base_languages: 'es' } });
    renderSearch(ref(null));
    setRoute({ query: { keywords: 'math', base_languages: 'fr' } });
    await flushPromises();
    expect(searchRequests()).toEqual([]);
  });

  it('searches the loaded descendant again when base_languages changes', async () => {
    const descendant = ref(null);
    setRoute({ query: { keywords: 'math', base_languages: 'es' } });
    renderSearch(descendant);
    set(descendant, { tree_id: 1, lft: 1, rght: 10 });
    await flushPromises();
    ContentNodeResource.list.mockClear();
    setRoute({ query: { keywords: 'math', base_languages: 'fr' } });
    await flushPromises();
    expect(searchRequests()).toEqual([
      expect.objectContaining({ tree_id: 1, base_languages: 'fr' }),
    ]);
  });
});
