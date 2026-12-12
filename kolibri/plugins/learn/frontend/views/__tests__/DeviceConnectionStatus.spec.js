import { render, screen } from '@testing-library/vue';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { NetworkLocationResource } from 'kolibri-common/apiResources/NetworkLocationResource';
import RemoteChannelResource from 'kolibri-common/apiResources/RemoteChannelResource';
import DeviceConnectionStatus from '../DeviceConnectionStatus';

const STUDIO_ID = 'studio-instance-id';
const PEER_INSTANCE_ID = 'peer-instance-id';
const PEER_PK = 'peer-pk';
const OTHER_PEER_ID = 'other-peer-id';
const POLL_INTERVAL = 5000;

jest.mock('kolibri-plugin-data', () => ({
  __esModule: true,
  default: { studioDevice: { instance_id: 'studio-instance-id' } },
}));

jest.mock('kolibri-common/apiResources/NetworkLocationResource', () => ({
  NetworkLocationResource: {
    retrieve: jest.fn(),
    list: jest.fn(() => Promise.resolve([])),
  },
}));

jest.mock('kolibri-common/apiResources/RemoteChannelResource', () => ({
  __esModule: true,
  default: { getKolibriStudioStatus: jest.fn() },
}));

function disconnectedBadge() {
  return screen.queryByRole('button', { name: coreStrings.disconnected$() });
}

async function settlePoll(ms = 0) {
  await jest.advanceTimersByTimeAsync(ms);
}

describe('DeviceConnectionStatus', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    jest.useFakeTimers();
  });

  afterEach(() => {
    jest.useRealTimers();
  });

  it.each([
    ['instance_id', PEER_INSTANCE_ID],
    ['primary key', PEER_PK],
  ])('shows no badge for a reachable peer routed by its %s', async (_, deviceId) => {
    NetworkLocationResource.retrieve.mockResolvedValue({ available: true });
    render(DeviceConnectionStatus, { props: { deviceId } });
    await settlePoll();
    expect(disconnectedBadge()).not.toBeInTheDocument();
    expect(NetworkLocationResource.retrieve).toHaveBeenCalledWith(deviceId);
  });

  it('shows the badge for a peer reported unavailable', async () => {
    NetworkLocationResource.retrieve.mockResolvedValue({ available: false });
    render(DeviceConnectionStatus, { props: { deviceId: PEER_INSTANCE_ID } });
    await settlePoll();
    expect(disconnectedBadge()).toBeInTheDocument();
  });

  it('shows the badge after a failed poll and clears it once a later poll reaches the peer', async () => {
    NetworkLocationResource.retrieve
      .mockRejectedValueOnce(new Error())
      .mockResolvedValue({ available: true });
    render(DeviceConnectionStatus, { props: { deviceId: PEER_INSTANCE_ID } });
    await settlePoll();
    expect(disconnectedBadge()).toBeInTheDocument();

    await settlePoll(POLL_INTERVAL);
    expect(disconnectedBadge()).not.toBeInTheDocument();
  });

  it('shows the badge after a failed Studio check and clears it once a later check succeeds', async () => {
    RemoteChannelResource.getKolibriStudioStatus
      .mockRejectedValueOnce(new Error())
      .mockResolvedValue({ available: true });
    render(DeviceConnectionStatus, { props: { deviceId: STUDIO_ID } });
    await settlePoll();
    expect(disconnectedBadge()).toBeInTheDocument();

    await settlePoll(POLL_INTERVAL);
    expect(disconnectedBadge()).not.toBeInTheDocument();
  });

  it('shows no badge before any poll answers', async () => {
    NetworkLocationResource.retrieve.mockReturnValue(new Promise(() => {}));
    render(DeviceConnectionStatus, { props: { deviceId: PEER_INSTANCE_ID } });
    await settlePoll();
    expect(disconnectedBadge()).not.toBeInTheDocument();
  });

  it('polls the new peer when the routed device changes', async () => {
    NetworkLocationResource.retrieve.mockImplementation(id =>
      Promise.resolve({ available: id === PEER_INSTANCE_ID }),
    );
    const { updateProps } = render(DeviceConnectionStatus, {
      props: { deviceId: PEER_INSTANCE_ID },
    });
    await settlePoll();
    expect(disconnectedBadge()).not.toBeInTheDocument();

    await updateProps({ deviceId: OTHER_PEER_ID });
    await settlePoll(POLL_INTERVAL);
    expect(disconnectedBadge()).toBeInTheDocument();
    expect(NetworkLocationResource.retrieve).toHaveBeenLastCalledWith(OTHER_PEER_ID);
  });
});
