import { useRoute } from 'vue-router/composables'; // eslint-disable-line
import { NetworkLocationResource } from 'kolibri-common/apiResources/NetworkLocationResource';
import { currentDeviceData } from '../currentDeviceData';
import { setCurrentDevice } from '../useDevices';

jest.mock('vue-router/composables', () => ({
  useRoute: jest.fn(),
}));

jest.mock('kolibri-common/apiResources/NetworkLocationResource', () => ({
  NetworkLocationResource: {
    retrieve: jest.fn(),
  },
}));

const PK = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa';
const IID = 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb';
const BASE_URL = 'http://peer.local:8080/';
const DEVICE_NAME = 'Peer device';

async function readCurrentDeviceData(currentId, routedId) {
  await setCurrentDevice(currentId);
  useRoute.mockReturnValue({ params: { deviceId: routedId } });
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
});
