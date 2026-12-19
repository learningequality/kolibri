import { ref } from 'vue';
import { render, screen, within, fireEvent, waitFor } from '@testing-library/vue';
import useKResponsiveWindow from 'kolibri-design-system/lib/composables/useKResponsiveWindow';
import TaskResource from 'kolibri/apiResources/TaskResource';
import FacilityResource from 'kolibri-common/apiResources/FacilityResource';
import { crossComponentTranslator } from 'kolibri/utils/i18n';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { TaskStatuses, TaskTypes } from 'kolibri-common/utils/syncTaskUtils';
import FacilityNameAndSyncStatus from 'kolibri-common/components/syncComponentSet/FacilityNameAndSyncStatus';
import SelectSyncSourceModal from 'kolibri-common/components/syncComponentSet/SelectSyncSourceModal';
import {
  fetchDevices,
  updateConnectionStatus,
  deviceHasMatchingFacility,
} from 'kolibri-common/components/syncComponentSet/SelectDeviceModalGroup/api';
import {
  FACILITY_ID,
  FACILITY_NAME,
  syncSchedule,
} from 'kolibri-common/utils/__tests__/syncSchedule';
import FacilitiesPage from '../index.vue';

jest.mock('kolibri/urls');
jest.mock('kolibri-design-system/lib/composables/useKResponsiveWindow');
jest.mock('kolibri-plugin-data', () => ({
  __esModule: true,
  default: { deprecationWarnings: {} },
}));
jest.mock('kolibri/apiResources/TaskResource', () => ({
  list: jest.fn(),
  startTask: jest.fn(),
}));
jest.mock('kolibri-common/apiResources/FacilityResource', () => ({
  useList: jest.fn(),
}));
jest.mock('kolibri-common/components/syncComponentSet/SelectDeviceModalGroup/api', () => ({
  fetchDevices: jest.fn(),
  updateConnectionStatus: jest.fn(),
  deviceHasMatchingFacility: jest.fn(),
}));

const { syncing$, syncFailed$, neverSynced$ } = crossComponentTranslator(FacilityNameAndSyncStatus);
const { facilitiesLabel$, syncAction$, continueAction$ } = coreStrings;
const { localNetworkLabel$, localNetworkDescription$ } =
  crossComponentTranslator(SelectSyncSourceModal);

const peerSourceAccessibleName = () => `${localNetworkLabel$()} ${localNetworkDescription$()}`;
const savedDeviceAccessibleName = device => `${device.nickname} ${device.base_url}`;

const PEER_DEVICE = {
  id: 'peerdevice1',
  instance_id: 'peerdevice1',
  nickname: 'Peer Device',
  device_name: 'Peer Device',
  base_url: 'http://peer.local:8080',
  application: 'kolibri',
  available: true,
  is_local: true,
  since_last_accessed: 0,
  subset_of_users_device: false,
  kolibri_version: '0.18.0',
  location_type: 'static',
};

const FACILITY = {
  id: FACILITY_ID,
  name: FACILITY_NAME,
  dataset: { registered: true },
  last_successful_sync: null,
  last_failed_sync: null,
};

const OTHER_FACILITY = {
  ...FACILITY,
  id: 'otherfac1234567',
  name: 'Other Facility',
};

function minutesAgo(minutes) {
  return new Date(Date.now() - minutes * 60000).toISOString();
}

function peerSync({ status, finishedMinutesAgo = 0 }) {
  const finished = status !== TaskStatuses.RUNNING;
  return {
    ...syncSchedule({
      status,
      lastFinishedStatus: finished ? status : null,
      minutesAgo: finishedMinutesAgo,
    }),
    id: 'peer1',
    type: TaskTypes.SYNCPEERFULL,
    repeat: 0,
    repeat_interval: 0,
    clearable: finished,
  };
}

async function renderPage(
  tasks,
  { loading = false, facilities = [FACILITY], windowIsSmall = false } = {},
) {
  useKResponsiveWindow.mockImplementation(() => ({ windowIsSmall: ref(windowIsSmall) }));
  TaskResource.list.mockResolvedValue(tasks);
  FacilityResource.useList.mockReturnValue({
    data: ref(facilities),
    loading: ref(loading),
    fetchData: jest.fn(),
  });
  const rendered = render(FacilitiesPage, {
    routes: [{ path: '/facilities/tasks', name: 'FACILITIES_TASKS_PAGE' }],
  });
  await global.flushPromises();
  return rendered;
}

describe('FacilitiesPage', () => {
  afterEach(() => {
    jest.useRealTimers();
  });

  it('titles the tab with its visible header, the only h1', async () => {
    document.title = '';
    await renderPage([]);

    expect(document.title).toBe(`${facilitiesLabel$()} - Kolibri`);
    const headings = screen.queryAllByRole('heading', { level: 1 });
    expect(headings).toHaveLength(1);
    expect(headings[0]).toHaveTextContent(facilitiesLabel$());
  });

  it('shows a facility as syncing while its scheduled sync is running', async () => {
    await renderPage([syncSchedule({ status: TaskStatuses.RUNNING })]);

    expect(screen.getByText(syncing$())).toBeInTheDocument();
  });

  it('does not show a facility as syncing between runs of its sync schedule', async () => {
    await renderPage([syncSchedule({ lastFinishedStatus: TaskStatuses.COMPLETED })]);

    expect(screen.getByText(FACILITY_NAME)).toBeInTheDocument();
    expect(screen.queryByText(syncing$())).not.toBeInTheDocument();
  });

  it('keeps the facility rows on screen while a refetch is in flight', async () => {
    await renderPage([syncSchedule({ lastFinishedStatus: TaskStatuses.COMPLETED })], {
      loading: true,
    });

    expect(screen.getByText(FACILITY_NAME)).toBeInTheDocument();
  });

  it('stops polling facility tasks once the page is gone', async () => {
    jest.useFakeTimers();
    const { unmount } = await renderPage([]);
    TaskResource.list.mockClear();

    unmount();
    await jest.advanceTimersByTimeAsync(2000);

    expect(TaskResource.list).not.toHaveBeenCalled();
  });

  describe('failed sync status', () => {
    const LAYOUTS = {
      desktop: { windowIsSmall: false, rowsPerFacility: 1 },
      mobile: { windowIsSmall: true, rowsPerFacility: 2 },
    };
    let layout;

    beforeEach(() => {
      layout = LAYOUTS.desktop;
      jest.useFakeTimers();
    });

    const renderLayout = (tasks, options) =>
      renderPage(tasks, { ...options, windowIsSmall: layout.windowIsSmall });

    function facilityRowGroups() {
      const rows = screen.getAllByRole('row').slice(1);
      const groups = [];
      for (let i = 0; i < rows.length; i += layout.rowsPerFacility) {
        groups.push(rows.slice(i, i + layout.rowsPerFacility));
      }
      return groups;
    }

    function facilityRows() {
      return facilityRowGroups().map(group => group[0]);
    }

    function syncButton(index) {
      const group = facilityRowGroups()[index];
      return within(group[group.length - 1]).getByRole('button', { name: syncAction$() });
    }

    function syncStatus(row) {
      return within(row).getByTestId('sync-status');
    }

    async function nextPoll(tasks) {
      TaskResource.list.mockResolvedValueOnce(tasks);
      await jest.advanceTimersByTimeAsync(2000);
    }

    it('shows a failed one-off peer sync on its facility row only', async () => {
      await renderLayout([peerSync({ status: TaskStatuses.RUNNING })], {
        facilities: [FACILITY, OTHER_FACILITY],
      });

      await nextPoll([peerSync({ status: TaskStatuses.FAILED })]);

      const [failedRow, otherRow] = facilityRows();
      expect(syncStatus(failedRow)).toHaveTextContent(syncFailed$());
      expect(syncStatus(otherRow)).toHaveTextContent(neverSynced$());
    });

    it('shows a failed run of a scheduled sync on its facility row only', async () => {
      await renderLayout([syncSchedule({ status: TaskStatuses.RUNNING })], {
        facilities: [FACILITY, OTHER_FACILITY],
      });

      await nextPoll([syncSchedule({ lastFinishedStatus: TaskStatuses.FAILED })]);

      const [failedRow, otherRow] = facilityRows();
      expect(syncStatus(failedRow)).toHaveTextContent(syncFailed$());
      expect(syncStatus(otherRow)).toHaveTextContent(neverSynced$());
    });

    it('clears the failed status when a later sync of the facility succeeds', async () => {
      const failedPeerSync = peerSync({ status: TaskStatuses.FAILED, finishedMinutesAgo: 10 });
      await renderLayout([failedPeerSync], { facilities: [FACILITY, OTHER_FACILITY] });
      expect(syncStatus(facilityRows()[0])).toHaveTextContent(syncFailed$());

      await nextPoll([
        failedPeerSync,
        syncSchedule({ lastFinishedStatus: TaskStatuses.COMPLETED, minutesAgo: 1 }),
      ]);

      expect(syncStatus(facilityRows()[0])).not.toHaveTextContent(syncFailed$());
    });

    it.each([
      [
        'a cancelled run of a scheduled sync',
        syncSchedule({ lastFinishedStatus: TaskStatuses.CANCELED, minutesAgo: 1 }),
      ],
      [
        'a cancelled one-off peer sync',
        { ...peerSync({ status: TaskStatuses.CANCELED, finishedMinutesAgo: 1 }), id: 'peer2' },
      ],
    ])('keeps the failed status after %s', async (_, cancelled) => {
      const failedPeerSync = peerSync({ status: TaskStatuses.FAILED, finishedMinutesAgo: 10 });
      await renderLayout([failedPeerSync, cancelled], { facilities: [FACILITY, OTHER_FACILITY] });

      expect(syncStatus(facilityRows()[0])).toHaveTextContent(syncFailed$());
    });

    it('does not show a failed sync older than the last successful sync', async () => {
      await renderLayout([peerSync({ status: TaskStatuses.FAILED, finishedMinutesAgo: 10 })], {
        facilities: [{ ...FACILITY, last_successful_sync: minutesAgo(1) }, OTHER_FACILITY],
      });

      const [facilityRow] = facilityRows();
      expect(within(facilityRow).queryByTestId('sync-status')).not.toBeInTheDocument();
      expect(within(facilityRow).getByTestId('last-synced')).toBeInTheDocument();
    });

    it('clears the failed status when Sync brings the failed schedule forward', async () => {
      const failedSchedule = syncSchedule({ lastFinishedStatus: TaskStatuses.FAILED });
      const broughtForward = { ...failedSchedule, scheduled_datetime: new Date().toISOString() };
      TaskResource.startTask.mockResolvedValue(broughtForward);
      await renderLayout([failedSchedule], { facilities: [FACILITY, OTHER_FACILITY] });
      expect(syncStatus(facilityRows()[0])).toHaveTextContent(syncFailed$());

      TaskResource.list.mockResolvedValue([broughtForward]);
      await fireEvent.click(syncButton(0));
      const continueButton = await screen.findByRole('button', { name: continueAction$() });
      await waitFor(() => expect(continueButton).toBeEnabled());
      await fireEvent.click(continueButton);
      await global.flushPromises();

      expect(syncStatus(facilityRows()[0])).not.toHaveTextContent(syncFailed$());
      await jest.advanceTimersByTimeAsync(2000);
      expect(syncStatus(facilityRows()[0])).not.toHaveTextContent(syncFailed$());
    });

    describe('when the server rejects a sync start', () => {
      beforeEach(() => {
        TaskResource.startTask.mockRejectedValue(new Error('rejected'));
        fetchDevices.mockResolvedValue([PEER_DEVICE]);
        updateConnectionStatus.mockImplementation(device => Promise.resolve(device));
        deviceHasMatchingFacility.mockResolvedValue(true);
      });

      async function clickSync(index) {
        await fireEvent.click(syncButton(index));
      }

      async function clickContinue() {
        const continueButton = await screen.findByRole('button', { name: continueAction$() });
        await waitFor(() => expect(continueButton).toBeEnabled());
        await fireEvent.click(continueButton);
      }

      async function startKdpSync(index) {
        await clickSync(index);
        await clickContinue();
        await global.flushPromises();
      }

      it.each(Object.keys(LAYOUTS))(
        'shows a rejected peer sync start on its facility row only on %s',
        async layoutName => {
          layout = LAYOUTS[layoutName];
          await renderLayout([], { facilities: [FACILITY, OTHER_FACILITY] });

          await clickSync(0);
          await fireEvent.click(screen.getByRole('radio', { name: peerSourceAccessibleName() }));
          await clickContinue();
          await fireEvent.click(
            await screen.findByRole('radio', { name: savedDeviceAccessibleName(PEER_DEVICE) }),
          );
          await clickContinue();
          await global.flushPromises();

          const [failedRow, otherRow] = facilityRows();
          expect(syncStatus(failedRow)).toHaveTextContent(syncFailed$());
          expect(syncStatus(otherRow)).toHaveTextContent(neverSynced$());
        },
      );

      it('shows a rejected Data Portal sync start on its facility row only', async () => {
        await renderLayout([], { facilities: [FACILITY, OTHER_FACILITY] });

        await startKdpSync(0);

        const [failedRow, otherRow] = facilityRows();
        expect(syncStatus(failedRow)).toHaveTextContent(syncFailed$());
        expect(syncStatus(otherRow)).toHaveTextContent(neverSynced$());
      });

      it('clears a rejected start when a later sync of the facility succeeds', async () => {
        await renderLayout([], { facilities: [FACILITY, OTHER_FACILITY] });
        await startKdpSync(0);
        expect(syncStatus(facilityRows()[0])).toHaveTextContent(syncFailed$());

        TaskResource.list.mockImplementationOnce(() =>
          Promise.resolve([
            syncSchedule({ lastFinishedStatus: TaskStatuses.COMPLETED, minutesAgo: 0 }),
          ]),
        );
        await jest.advanceTimersByTimeAsync(2000);

        expect(syncStatus(facilityRows()[0])).not.toHaveTextContent(syncFailed$());
      });
    });
  });
});
