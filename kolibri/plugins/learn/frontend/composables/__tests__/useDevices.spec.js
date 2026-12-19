import { reactive } from 'vue';
import { render } from '@testing-library/vue';
import flushPromises from 'flush-promises';
import { NetworkLocationResource } from 'kolibri-common/apiResources/NetworkLocationResource';
import ChannelResource from 'kolibri-common/apiResources/ChannelResource';
import RemoteChannelResource from 'kolibri-common/apiResources/RemoteChannelResource';
import useUser from 'kolibri/composables/useUser';
import plugin_data from 'kolibri-plugin-data';
import useDevices from '../useDevices';

const PEER_21 = {
  instance_id: 'peer-21',
  base_url: 'http://peer-21',
  kolibri_version: '0.21.0',
  available: true,
};
const PEER_20 = {
  instance_id: 'peer-20',
  base_url: 'http://peer-20',
  kolibri_version: '0.20.3',
  available: true,
};

const { canManageContent: mockCanManageContent, hasRole: mockHasRole } = useUser();

const mockStore = {};
jest.mock('lockr', () => ({
  get: jest.fn((key, missing) => (key in mockStore ? mockStore[key] : missing)),
  set: jest.fn((key, value) => {
    mockStore[key] = value;
  }),
}));

jest.mock('kolibri-plugin-data', () => ({
  __esModule: true,
  default: {
    studioDevice: {
      base_url: 'https://studio.example',
      instance_id: 'studio-instance-id',
      kolibri_version: '0.16.0',
    },
  },
}));

jest.mock('kolibri/composables/useUser', () => {
  const { ref } = jest.requireActual('vue');
  const { useUserMock } = jest.requireActual('kolibri/composables/__mocks__/useUser');
  const canManageContent = ref(false);
  const hasRole = ref(false);
  return {
    __esModule: true,
    default: () => ({
      ...useUserMock({ isUserLoggedIn: true, currentUserId: 'user-1' }),
      canManageContent,
      hasRole,
    }),
  };
});

jest.mock('kolibri-common/apiResources/NetworkLocationResource', () => ({
  NetworkLocationResource: { retrieve: jest.fn(), list: jest.fn() },
}));

jest.mock('kolibri-common/apiResources/ChannelResource', () => ({
  __esModule: true,
  default: { list: jest.fn() },
}));

jest.mock('kolibri-common/apiResources/RemoteChannelResource', () => ({
  __esModule: true,
  default: { getKolibriStudioStatus: jest.fn() },
}));

const mockRoute = reactive({ name: 'LIBRARY', params: {}, query: {} });
jest.mock('vue-router/composables', () => ({
  useRoute: () => mockRoute,
  useRouter: jest.fn(),
}));

let deviceChannelsMap;

const DeviceChannelsProbe = {
  setup() {
    const devices = useDevices();
    devices.keepDeviceChannelsUpdated();
    deviceChannelsMap = devices.deviceChannelsMap;
    return {};
  },
  template: '<div></div>',
};

async function loadPreviews() {
  const { unmount } = render(DeviceChannelsProbe);
  await flushPromises();
  return unmount;
}

function channelParamsFor(baseurl) {
  return ChannelResource.list.mock.calls
    .map(([params]) => params)
    .filter(params => params.baseurl === baseurl);
}

function channelsFor(device, baseLanguages) {
  return [{ id: `${device.instance_id}-${baseLanguages}` }];
}

function holdChannelRequests() {
  const held = [];
  ChannelResource.list.mockImplementation(
    params =>
      new Promise(resolve => {
        held.push({
          baseurl: params.baseurl,
          baseLanguages: mockRoute.query.base_languages || mockStore['languagePreference_user-1'],
          resolve,
        });
      }),
  );
  return function resolveHeld(device, baseLanguages) {
    const requests = held.filter(
      request => request.baseurl === device.base_url && request.baseLanguages === baseLanguages,
    );
    requests.forEach(({ resolve }) => resolve(channelsFor(device, baseLanguages)));
    return flushPromises();
  };
}

describe('useDevices peer channel previews', () => {
  let unmount;

  beforeEach(() => {
    Object.keys(mockStore).forEach(key => delete mockStore[key]);
    mockStore['languagePreference_user-1'] = 'es';
    jest.clearAllMocks();
    mockRoute.query = {};
    mockCanManageContent.value = false;
    mockHasRole.value = false;
    NetworkLocationResource.list.mockResolvedValue([PEER_21, PEER_20]);
    RemoteChannelResource.getKolibriStudioStatus.mockResolvedValue({
      available: true,
      kolibri_version: '0.16.0',
    });
    ChannelResource.list.mockResolvedValue([]);
  });

  afterEach(() => {
    unmount();
  });

  it("sends a 0.21 peer the route's base_languages and include_coach_content false", async () => {
    mockRoute.query = { base_languages: 'es' };
    unmount = await loadPreviews();
    expect(channelParamsFor(PEER_21.base_url)).toEqual([
      expect.objectContaining({ base_languages: 'es', include_coach_content: false }),
    ]);
  });

  it('sends a pre-0.21 peer include_coach_content false and no base_languages', async () => {
    unmount = await loadPreviews();
    const calls = channelParamsFor(PEER_20.base_url);
    expect(calls).toEqual([expect.objectContaining({ include_coach_content: false })]);
    expect(calls[0]).not.toHaveProperty('base_languages');
  });

  it('sends Studio the stored base_languages and include_coach_content false', async () => {
    mockCanManageContent.value = true;
    unmount = await loadPreviews();
    expect(channelParamsFor(plugin_data.studioDevice.base_url)).toEqual([
      expect.objectContaining({ base_languages: 'es', include_coach_content: false }),
    ]);
  });

  it('sends include_coach_content true for a user with a role', async () => {
    mockHasRole.value = true;
    unmount = await loadPreviews();
    expect(channelParamsFor(PEER_21.base_url)).toEqual([
      expect.objectContaining({ include_coach_content: true }),
    ]);
  });

  describe('when baseLanguages changes', () => {
    const PEERS = [PEER_21, PEER_20];

    beforeEach(() => {
      ChannelResource.list.mockImplementation(params =>
        Promise.resolve(
          channelsFor(
            PEERS.find(peer => peer.base_url === params.baseurl),
            'es',
          ),
        ),
      );
    });

    it('sends no second request when seeding writes the same value into the route', async () => {
      unmount = await loadPreviews();
      mockRoute.query = { base_languages: 'es', keywords: 'x' };
      await flushPromises();
      expect(channelParamsFor(PEER_21.base_url)).toEqual([
        expect.objectContaining({ base_languages: 'es' }),
      ]);
      expect(channelParamsFor(PEER_20.base_url)).toHaveLength(1);
    });

    it('refetches every peer and keeps the old previews until the new ones arrive', async () => {
      unmount = await loadPreviews();
      const resolveHeld = holdChannelRequests();
      mockRoute.query = { base_languages: 'fr' };
      await flushPromises();
      expect(deviceChannelsMap.value).toEqual({
        [PEER_21.instance_id]: channelsFor(PEER_21, 'es'),
        [PEER_20.instance_id]: channelsFor(PEER_20, 'es'),
      });
      await resolveHeld(PEER_21, 'fr');
      await resolveHeld(PEER_20, 'fr');
      expect(channelParamsFor(PEER_21.base_url)).toEqual([
        expect.objectContaining({ base_languages: 'es' }),
        expect.objectContaining({ base_languages: 'fr' }),
      ]);
      expect(channelParamsFor(PEER_20.base_url)).toHaveLength(2);
      expect(deviceChannelsMap.value).toEqual({
        [PEER_21.instance_id]: channelsFor(PEER_21, 'fr'),
        [PEER_20.instance_id]: channelsFor(PEER_20, 'fr'),
      });
    });

    it('keeps the new preview when an older request resolves after it', async () => {
      const resolveHeld = holdChannelRequests();
      unmount = await loadPreviews();
      mockRoute.query = { base_languages: 'fr' };
      await flushPromises();
      await resolveHeld(PEER_21, 'fr');
      await resolveHeld(PEER_21, 'es');
      expect(deviceChannelsMap.value[PEER_21.instance_id]).toEqual(channelsFor(PEER_21, 'fr'));
    });
  });
});
