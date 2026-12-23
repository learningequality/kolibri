import { ref } from 'vue';
import { render, screen, within } from '@testing-library/vue';
import useKResponsiveWindow from 'kolibri-design-system/lib/composables/useKResponsiveWindow';
import TaskResource from 'kolibri/apiResources/TaskResource';
import FacilityResource from 'kolibri-common/apiResources/FacilityResource';
import { crossComponentTranslator } from 'kolibri/utils/i18n';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { TaskStatuses, TaskTypes } from 'kolibri-common/utils/syncTaskUtils';
import FacilityNameAndSyncStatus from 'kolibri-common/components/syncComponentSet/FacilityNameAndSyncStatus';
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
}));
jest.mock('kolibri-common/apiResources/FacilityResource', () => ({
  useList: jest.fn(),
}));

const { syncing$, syncFailed$, neverSynced$ } = crossComponentTranslator(FacilityNameAndSyncStatus);
const { facilitiesLabel$ } = coreStrings;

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
  useKResponsiveWindow.mockReturnValue({ windowIsSmall: ref(windowIsSmall) });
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
    beforeEach(() => {
      jest.useFakeTimers();
    });

    function facilityRows() {
      return screen.getAllByRole('row').slice(1);
    }

    function syncStatus(row) {
      return within(row).getByTestId('sync-status');
    }

    async function nextPoll(tasks) {
      TaskResource.list.mockResolvedValueOnce(tasks);
      await jest.advanceTimersByTimeAsync(2000);
    }

    it('shows a failed one-off peer sync on its facility row only', async () => {
      await renderPage([peerSync({ status: TaskStatuses.RUNNING })], {
        facilities: [FACILITY, OTHER_FACILITY],
      });

      await nextPoll([peerSync({ status: TaskStatuses.FAILED })]);

      const [failedRow, otherRow] = facilityRows();
      expect(syncStatus(failedRow)).toHaveTextContent(syncFailed$());
      expect(syncStatus(otherRow)).toHaveTextContent(neverSynced$());
    });

    it('shows a failed run of a scheduled sync on its facility row only', async () => {
      await renderPage([syncSchedule({ status: TaskStatuses.RUNNING })], {
        facilities: [FACILITY, OTHER_FACILITY],
      });

      await nextPoll([syncSchedule({ lastFinishedStatus: TaskStatuses.FAILED })]);

      const [failedRow, otherRow] = facilityRows();
      expect(syncStatus(failedRow)).toHaveTextContent(syncFailed$());
      expect(syncStatus(otherRow)).toHaveTextContent(neverSynced$());
    });

    it('shows a failed sync on the small-window layout', async () => {
      await renderPage([peerSync({ status: TaskStatuses.FAILED })], { windowIsSmall: true });

      expect(screen.getByTestId('sync-status')).toHaveTextContent(syncFailed$());
    });

    it('clears the failed status when a later sync of the facility succeeds', async () => {
      const failedPeerSync = peerSync({ status: TaskStatuses.FAILED, finishedMinutesAgo: 10 });
      await renderPage([failedPeerSync], { facilities: [FACILITY, OTHER_FACILITY] });
      expect(syncStatus(facilityRows()[0])).toHaveTextContent(syncFailed$());

      await nextPoll([
        failedPeerSync,
        syncSchedule({ lastFinishedStatus: TaskStatuses.COMPLETED, minutesAgo: 1 }),
      ]);

      expect(syncStatus(facilityRows()[0])).not.toHaveTextContent(syncFailed$());
    });

    it('keeps the failed status after a cancelled run of a scheduled sync', async () => {
      const failedPeerSync = peerSync({ status: TaskStatuses.FAILED, finishedMinutesAgo: 10 });
      const cancelled = syncSchedule({ lastFinishedStatus: TaskStatuses.CANCELED, minutesAgo: 1 });
      await renderPage([failedPeerSync, cancelled], { facilities: [FACILITY, OTHER_FACILITY] });

      expect(syncStatus(facilityRows()[0])).toHaveTextContent(syncFailed$());
    });

    it('does not show a failed sync older than the last successful sync', async () => {
      await renderPage([peerSync({ status: TaskStatuses.FAILED, finishedMinutesAgo: 10 })], {
        facilities: [{ ...FACILITY, last_successful_sync: minutesAgo(1) }, OTHER_FACILITY],
      });

      const [facilityRow] = facilityRows();
      expect(within(facilityRow).queryByTestId('sync-status')).not.toBeInTheDocument();
      expect(within(facilityRow).getByTestId('last-synced')).toBeInTheDocument();
    });
  });
});
