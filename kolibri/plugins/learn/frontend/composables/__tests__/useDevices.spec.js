import { reactive } from 'vue';
import { cleanup, render } from '@testing-library/vue';
import flushPromises from 'flush-promises';
import { NetworkLocationResource } from 'kolibri-common/apiResources/NetworkLocationResource';
import ChannelResource from 'kolibri-common/apiResources/ChannelResource';
import RemoteChannelResource from 'kolibri-common/apiResources/RemoteChannelResource';
import useUser from 'kolibri/composables/useUser';
import plugin_data from 'kolibri-plugin-data';
import logger from 'kolibri-logging';
import { KolibriStudioId } from '../../constants';
import { currentDeviceData } from '../currentDeviceData';
import useDevices, { setCurrentDevice } from '../useDevices';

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

const mockLogger = logger.getLogger();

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

jest.mock('kolibri-logging', () => {
  const mockedLogger = { warn: jest.fn() };
  return { __esModule: true, default: { getLogger: () => mockedLogger } };
});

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

async function loadPreviews() {
  let devices;
  render({
    setup() {
      devices = useDevices();
      devices.keepDeviceChannelsUpdated();
      return {};
    },
    template: '<div></div>',
  });
  await flushPromises();
  return devices;
}

function channelParamsFor(baseurl) {
  return ChannelResource.list.mock.calls
    .map(([params]) => params)
    .filter(params => params.baseurl === baseurl);
}

function channelsFor(device, baseLanguages) {
  return [{ id: `${device.instance_id}-${baseLanguages}` }];
}

function pending() {
  let resolve;
  const promise = new Promise(res => {
    resolve = res;
  });
  return { promise, resolve };
}

function hideChannelsByLanguage(
  answerUnfiltered = () => Promise.resolve(channelsFor(PEER_21, 'fr')),
) {
  ChannelResource.list.mockImplementation(({ base_languages, baseurl }) =>
    base_languages || baseurl === PEER_20.base_url ? Promise.resolve([]) : answerUnfiltered(),
  );
}

async function pollDevices() {
  jest.advanceTimersByTime(5000);
  await flushPromises();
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
  return function resolveHeld(
    device,
    baseLanguages,
    channels = channelsFor(device, baseLanguages),
  ) {
    const requests = held.filter(
      request => request.baseurl === device.base_url && request.baseLanguages === baseLanguages,
    );
    requests.forEach(({ resolve }) => resolve(channels));
    return flushPromises();
  };
}

describe('useDevices peer channel previews', () => {
  afterEach(() => {
    jest.useRealTimers();
  });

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
    ChannelResource.list.mockResolvedValue([{ id: 'channel' }]);
  });

  it("sends a 0.21 peer the route's base_languages and include_coach_content false", async () => {
    mockRoute.query = { base_languages: 'fr' };
    await loadPreviews();
    expect(channelParamsFor(PEER_21.base_url)).toEqual([
      expect.objectContaining({ base_languages: 'fr', include_coach_content: false }),
    ]);
  });

  it('sends a pre-0.21 peer include_coach_content false and no base_languages', async () => {
    await loadPreviews();
    const calls = channelParamsFor(PEER_20.base_url);
    expect(calls).toEqual([expect.objectContaining({ include_coach_content: false })]);
    expect(calls[0]).not.toHaveProperty('base_languages');
  });

  it('sends Studio the stored base_languages and include_coach_content false', async () => {
    mockCanManageContent.value = true;
    await loadPreviews();
    expect(channelParamsFor(plugin_data.studioDevice.base_url)).toEqual([
      expect.objectContaining({ base_languages: 'es', include_coach_content: false }),
    ]);
  });

  it('sends include_coach_content true for a user with a role', async () => {
    mockHasRole.value = true;
    await loadPreviews();
    expect(channelParamsFor(PEER_21.base_url)).toEqual([
      expect.objectContaining({ include_coach_content: true }),
    ]);
  });

  it('asks a slow peer once and shows its answer', async () => {
    jest.useFakeTimers();
    const resolveHeld = holdChannelRequests();
    const { deviceChannelsMap } = await loadPreviews();
    await pollDevices();
    await pollDevices();
    expect(channelParamsFor(PEER_21.base_url)).toHaveLength(1);
    await resolveHeld(PEER_21, 'es');
    expect(deviceChannelsMap.value[PEER_21.instance_id]).toEqual(channelsFor(PEER_21, 'es'));
  });

  describe('isLanguageFilterEmpty', () => {
    beforeEach(() => hideChannelsByLanguage());

    it('is false once a peer with channels joins the peer that the filter emptied', async () => {
      jest.useFakeTimers();
      NetworkLocationResource.list.mockResolvedValue([PEER_21]);
      const { isLanguageFilterEmpty } = await loadPreviews();
      expect(isLanguageFilterEmpty.value).toBe(true);
      ChannelResource.list.mockResolvedValue([{ id: 'channel' }]);
      NetworkLocationResource.list.mockResolvedValue([PEER_21, PEER_20]);
      await pollDevices();
      expect(isLanguageFilterEmpty.value).toBe(false);
    });

    it('is false when the channel requests fail', async () => {
      const error = new Error('Peer unreachable');
      ChannelResource.list.mockRejectedValue(error);
      const { isLanguageFilterEmpty } = await loadPreviews();
      expect(isLanguageFilterEmpty.value).toBe(false);
      expect(mockLogger.warn).toHaveBeenCalledWith(
        expect.stringContaining(PEER_21.instance_id),
        error,
      );
    });

    it('is false once the peer that the filter emptied leaves the network', async () => {
      jest.useFakeTimers();
      const { isLanguageFilterEmpty } = await loadPreviews();
      expect(isLanguageFilterEmpty.value).toBe(true);
      NetworkLocationResource.list.mockResolvedValue([]);
      await pollDevices();
      expect(isLanguageFilterEmpty.value).toBe(false);
    });

    it('is false when the filtered peer has no channels in any language', async () => {
      ChannelResource.list.mockResolvedValue([]);
      const { isLanguageFilterEmpty, isLoadingChannels } = await loadPreviews();
      expect(isLoadingChannels.value).toBe(false);
      expect(isLanguageFilterEmpty.value).toBe(false);
    });

    it('waits for the unfiltered answer of a peer whose filtered answer is empty', async () => {
      const unfiltered = pending();
      hideChannelsByLanguage(() => unfiltered.promise);
      const { deviceChannelsMap, isLanguageFilterEmpty, isLoadingChannels } = await loadPreviews();
      expect(isLoadingChannels.value).toBe(true);
      expect(isLanguageFilterEmpty.value).toBe(false);
      unfiltered.resolve(channelsFor(PEER_21, 'fr'));
      await flushPromises();
      expect(isLoadingChannels.value).toBe(false);
      expect(isLanguageFilterEmpty.value).toBe(true);
      expect(deviceChannelsMap.value[PEER_21.instance_id]).toEqual([]);
      const [, unfilteredParams] = channelParamsFor(PEER_21.base_url);
      expect(unfilteredParams).toEqual(expect.objectContaining({ include_coach_content: false }));
      expect(unfilteredParams).not.toHaveProperty('base_languages');
    });

    it('sends no unfiltered request while another peer has yet to answer', async () => {
      const resolveHeld = holdChannelRequests();
      const { isLoadingChannels } = await loadPreviews();
      await resolveHeld(PEER_21, 'es', []);
      expect(channelParamsFor(PEER_21.base_url)).toHaveLength(1);
      expect(isLoadingChannels.value).toBe(true);
      await resolveHeld(PEER_20, 'es', []);
      expect(channelParamsFor(PEER_21.base_url)).toHaveLength(2);
      expect(isLoadingChannels.value).toBe(true);
    });

    it('sends the unfiltered request only once the last peer with channels leaves', async () => {
      jest.useFakeTimers();
      ChannelResource.list.mockImplementation(({ base_languages }) =>
        Promise.resolve(base_languages ? [] : [{ id: 'channel' }]),
      );
      const { isLanguageFilterEmpty, networkDevicesWithChannels } = await loadPreviews();
      await pollDevices();
      expect(networkDevicesWithChannels.value).toEqual([PEER_20]);
      expect(channelParamsFor(PEER_21.base_url)).toHaveLength(1);
      NetworkLocationResource.list.mockResolvedValue([PEER_21]);
      await pollDevices();
      expect(channelParamsFor(PEER_21.base_url)).toHaveLength(2);
      expect(isLanguageFilterEmpty.value).toBe(true);
      await pollDevices();
      expect(channelParamsFor(PEER_21.base_url)).toHaveLength(2);
    });

    it('is false when the unfiltered request of an emptied peer fails', async () => {
      hideChannelsByLanguage(() => Promise.reject(new Error('Peer unreachable')));
      const { isLanguageFilterEmpty, isLoadingChannels } = await loadPreviews();
      expect(isLoadingChannels.value).toBe(false);
      expect(isLanguageFilterEmpty.value).toBe(false);
    });
  });

  describe('isLoadingChannels', () => {
    beforeEach(() => hideChannelsByLanguage());

    it('is true until the device list arrives', async () => {
      const deviceList = pending();
      NetworkLocationResource.list.mockReturnValue(deviceList.promise);
      const { isLanguageFilterEmpty, isLoadingChannels } = await loadPreviews();
      expect(isLoadingChannels.value).toBe(true);
      expect(isLanguageFilterEmpty.value).toBe(false);
      deviceList.resolve([]);
      await flushPromises();
      expect(isLoadingChannels.value).toBe(false);
    });

    it('ends when the device list request fails, and shows peers once a later one succeeds', async () => {
      jest.useFakeTimers();
      ChannelResource.list.mockResolvedValue([{ id: 'channel' }]);
      const error = new Error('Server unreachable');
      NetworkLocationResource.list.mockRejectedValueOnce(error);
      const { isLoading, isLoadingChannels, networkDevicesWithChannels } = await loadPreviews();
      expect(isLoading.value).toBe(false);
      expect(isLoadingChannels.value).toBe(false);
      expect(mockLogger.warn).toHaveBeenCalledWith(expect.any(String), error);
      await pollDevices();
      expect(networkDevicesWithChannels.value).toHaveLength(2);
    });

    it('keeps the shown peers when a later device list request fails', async () => {
      jest.useFakeTimers();
      ChannelResource.list.mockResolvedValue([{ id: 'channel' }]);
      const { networkDevicesWithChannels } = await loadPreviews();
      NetworkLocationResource.list.mockRejectedValueOnce(new Error('Server unreachable'));
      await pollDevices();
      expect(NetworkLocationResource.list).toHaveBeenCalledTimes(2);
      expect(networkDevicesWithChannels.value).toHaveLength(2);
    });

    it('stays true through a device poll while the refetch is unanswered', async () => {
      jest.useFakeTimers();
      const { isLanguageFilterEmpty, isLoadingChannels } = await loadPreviews();
      expect(isLanguageFilterEmpty.value).toBe(true);
      holdChannelRequests();
      mockRoute.query = { base_languages: 'fr' };
      await flushPromises();
      await pollDevices();
      expect(NetworkLocationResource.list).toHaveBeenCalledTimes(2);
      expect(isLoadingChannels.value).toBe(true);
      expect(isLanguageFilterEmpty.value).toBe(false);
    });

    it('stays true when only the requests for a superseded language are answered', async () => {
      const { isLoadingChannels } = await loadPreviews();
      const resolveHeld = holdChannelRequests();
      mockRoute.query = { base_languages: 'fr' };
      await flushPromises();
      mockRoute.query = { base_languages: 'de' };
      await flushPromises();
      await resolveHeld(PEER_21, 'fr');
      await resolveHeld(PEER_20, 'fr');
      expect(isLoadingChannels.value).toBe(true);
    });

    it('is false once the current language is answered while an older request is open', async () => {
      const resolveHeld = holdChannelRequests();
      const { isLoadingChannels } = await loadPreviews();
      mockRoute.query = { base_languages: 'fr' };
      await flushPromises();
      ChannelResource.list.mockResolvedValue([]);
      await resolveHeld(PEER_21, 'fr', []);
      await resolveHeld(PEER_20, 'fr', []);
      expect(isLoadingChannels.value).toBe(false);
    });

    it('stays true through device polls until a slow peer answers', async () => {
      jest.useFakeTimers();
      NetworkLocationResource.list.mockResolvedValue([PEER_20]);
      const resolveHeld = holdChannelRequests();
      const { isLoadingChannels } = await loadPreviews();
      await pollDevices();
      await pollDevices();
      expect(isLoadingChannels.value).toBe(true);
      await resolveHeld(PEER_20, 'es', []);
      expect(isLoadingChannels.value).toBe(false);
    });

    it('ends when the only unanswered peer leaves the network', async () => {
      jest.useFakeTimers();
      holdChannelRequests();
      const { isLoadingChannels } = await loadPreviews();
      expect(isLoadingChannels.value).toBe(true);
      NetworkLocationResource.list.mockResolvedValue([]);
      await pollDevices();
      expect(isLoadingChannels.value).toBe(false);
    });

    it('returns to loading when the language changes, until a peer answers', async () => {
      const { isLanguageFilterEmpty, isLoadingChannels } = await loadPreviews();
      expect(isLoadingChannels.value).toBe(false);
      const resolveHeld = holdChannelRequests();
      mockRoute.query = { base_languages: 'fr' };
      await flushPromises();
      expect(isLoadingChannels.value).toBe(true);
      await resolveHeld(PEER_21, 'fr');
      expect(isLoadingChannels.value).toBe(false);
      expect(isLanguageFilterEmpty.value).toBe(false);
    });

    it('stays loading while one peer has failed and another has yet to answer', async () => {
      const { isLoadingChannels } = await loadPreviews();
      const answer = pending();
      ChannelResource.list.mockImplementation(({ baseurl }) =>
        baseurl === PEER_20.base_url
          ? Promise.reject(new Error('Peer unreachable'))
          : answer.promise,
      );
      mockRoute.query = { base_languages: 'fr' };
      await flushPromises();
      expect(isLoadingChannels.value).toBe(true);
      answer.resolve([]);
      await flushPromises();
      expect(isLoadingChannels.value).toBe(false);
    });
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
      await loadPreviews();
      mockRoute.query = { base_languages: 'es', keywords: 'x' };
      await flushPromises();
      expect(channelParamsFor(PEER_21.base_url)).toEqual([
        expect.objectContaining({ base_languages: 'es' }),
      ]);
      expect(channelParamsFor(PEER_20.base_url)).toHaveLength(1);
    });

    it('refetches every peer and keeps the old previews until the new ones arrive', async () => {
      const { deviceChannelsMap, isLoadingChannels } = await loadPreviews();
      const resolveHeld = holdChannelRequests();
      mockRoute.query = { base_languages: 'fr' };
      await flushPromises();
      expect(isLoadingChannels.value).toBe(false);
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

    it('removes an emptied preview before the unfiltered request answers', async () => {
      const { deviceChannelsMap, isLoadingChannels, networkDevicesWithChannels } =
        await loadPreviews();
      const unfiltered = pending();
      hideChannelsByLanguage(() => unfiltered.promise);
      mockRoute.query = { base_languages: 'fr' };
      await flushPromises();
      expect(deviceChannelsMap.value[PEER_21.instance_id]).toEqual([]);
      expect(networkDevicesWithChannels.value).toEqual([]);
      expect(isLoadingChannels.value).toBe(true);
      unfiltered.resolve([]);
      await flushPromises();
      expect(isLoadingChannels.value).toBe(false);
    });

    it('keeps the new preview when an older request resolves after it', async () => {
      const resolveHeld = holdChannelRequests();
      const { deviceChannelsMap } = await loadPreviews();
      mockRoute.query = { base_languages: 'fr' };
      await flushPromises();
      await resolveHeld(PEER_21, 'fr');
      await resolveHeld(PEER_21, 'es');
      expect(deviceChannelsMap.value[PEER_21.instance_id]).toEqual(channelsFor(PEER_21, 'fr'));
    });

    it('sends no unfiltered request after an empty answer for a superseded language', async () => {
      const resolveHeld = holdChannelRequests();
      await loadPreviews();
      mockRoute.query = { base_languages: 'fr' };
      await flushPromises();
      await resolveHeld(PEER_21, 'es', []);
      expect(channelParamsFor(PEER_21.base_url)).toEqual([
        expect.objectContaining({ base_languages: 'es' }),
        expect.objectContaining({ base_languages: 'fr' }),
      ]);
    });

    it('sends no unfiltered request after an empty answer that arrives once unmounted', async () => {
      const resolveHeld = holdChannelRequests();
      await loadPreviews();
      cleanup();
      await resolveHeld(PEER_21, 'es', []);
      expect(channelParamsFor(PEER_21.base_url)).toEqual([
        expect.objectContaining({ base_languages: 'es' }),
      ]);
    });

    it('asks a peer again when it returns after the language changed without it', async () => {
      jest.useFakeTimers();
      const resolveHeld = holdChannelRequests();
      const { deviceChannelsMap } = await loadPreviews();
      NetworkLocationResource.list.mockResolvedValue([]);
      await pollDevices();
      mockRoute.query = { base_languages: 'fr' };
      await flushPromises();
      NetworkLocationResource.list.mockResolvedValue([PEER_21]);
      await pollDevices();
      await resolveHeld(PEER_21, 'es');
      await resolveHeld(PEER_21, 'fr');
      expect(deviceChannelsMap.value[PEER_21.instance_id]).toEqual(channelsFor(PEER_21, 'fr'));
    });
  });
});

const PK = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa';
const IID = 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb';
const BASE_URL = 'http://peer.local:8080/';
const DEVICE_NAME = 'Peer device';

async function readCurrentDeviceData(currentId, routedId) {
  await setCurrentDevice(currentId);
  mockRoute.params = { deviceId: routedId };
  const { baseurl, deviceName, instanceId } = currentDeviceData();
  return { baseurl: baseurl.value, deviceName: deviceName.value, instanceId: instanceId.value };
}

describe('currentDeviceData', () => {
  beforeEach(() => {
    NetworkLocationResource.retrieve.mockResolvedValue({
      id: PK,
      instance_id: IID,
      base_url: BASE_URL,
      device_name: DEVICE_NAME,
    });
  });

  it.each([
    ['primary key', PK],
    ['instance id', IID],
  ])("returns the peer's data when the route carries its %s", async (_, routedId) => {
    expect(await readCurrentDeviceData(routedId, routedId)).toEqual({
      baseurl: BASE_URL,
      deviceName: DEVICE_NAME,
      instanceId: IID,
    });
  });

  it('returns nothing when the route carries another device id', async () => {
    expect(await readCurrentDeviceData(PK, 'cccccccccccccccccccccccccccccccc')).toEqual({
      baseurl: undefined,
      deviceName: undefined,
      instanceId: undefined,
    });
  });

  it.each([
    ['another peer', IID],
    ['Kolibri Studio', KolibriStudioId],
  ])('keeps %s current when an earlier lookup lands last', async (_, laterId) => {
    mockCanManageContent.value = true;
    const lookup = pending();
    NetworkLocationResource.retrieve.mockReturnValueOnce(lookup.promise);
    const earlier = setCurrentDevice('earlier-peer');
    const { base_url } = await setCurrentDevice(laterId);
    lookup.resolve({ id: 'earlier-peer', base_url: 'http://earlier-peer' });
    await earlier;
    mockRoute.params = { deviceId: laterId };
    expect(base_url).toBeTruthy();
    expect(currentDeviceData().baseurl.value).toBe(base_url);
  });
});
