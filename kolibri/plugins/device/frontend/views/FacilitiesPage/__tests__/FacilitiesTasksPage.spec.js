import { render, screen } from '@testing-library/vue';
import escapeRegExp from 'lodash/escapeRegExp';
import TaskResource from 'kolibri/apiResources/TaskResource';
import { coreString, coreStrings } from 'kolibri/uiText/commonCoreStrings';
import {
  syncFacilityTaskDisplayInfo,
  SyncTaskStatuses,
  TaskStatuses,
  TaskTypes,
} from 'kolibri-common/utils/syncTaskUtils';
import { getTaskString } from 'kolibri-common/uiText/tasks';
import { syncSchedule } from 'kolibri-common/utils/__tests__/syncSchedule';
import { deviceStrings } from '../../commonDeviceStrings';
import FacilitiesTasksPage from '../FacilitiesTasksPage';

jest.mock('kolibri/apiResources/TaskResource', () => ({
  list: jest.fn(),
}));

const { emptyTasksMessage$ } = deviceStrings;
const { tasksLabel$ } = coreStrings;

const syncHeading = () => syncFacilityTaskDisplayInfo(syncSchedule()).headingMsg;

async function renderPage(tasks) {
  TaskResource.list.mockResolvedValue(tasks);
  render(FacilitiesTasksPage, {
    routes: [{ path: '/facilities', name: 'FACILITIES_PAGE' }],
  });
  // Let the poll resolve, so an empty list and a filtered-out one differ.
  await global.flushPromises();
}

describe('FacilitiesTasksPage', () => {
  it('titles the tab with its visible header, the only h1', async () => {
    document.title = '';
    await renderPage([]);

    expect(document.title).toBe(`${tasksLabel$()} - Kolibri`);
    const headings = screen.queryAllByRole('heading', { level: 1 });
    expect(headings).toHaveLength(1);
    expect(headings[0]).toHaveTextContent(tasksLabel$());
  });

  it('lists a repeating sync showing the run that just finished, with no clear or retry', async () => {
    const task = syncSchedule({ lastFinishedStatus: TaskStatuses.COMPLETED });
    // Wording is asserted in syncTaskUtils.spec.js; here only that it is rendered.
    const { statusMsg, bytesTransferredMsg } = syncFacilityTaskDisplayInfo(task);
    await renderPage([task]);

    expect(screen.getByText(syncHeading())).toBeInTheDocument();
    expect(screen.getByText(statusMsg)).toBeInTheDocument();
    expect(screen.getByText(bytesTransferredMsg)).toBeInTheDocument();
    for (const action of ['clearAction', 'retryAction', 'cancelAction']) {
      expect(screen.queryByRole('button', { name: coreString(action) })).not.toBeInTheDocument();
    }
  });

  it.each([
    [TaskStatuses.FAILED, SyncTaskStatuses.PENDING, 'taskFailedStatus'],
    [TaskStatuses.FAILED, SyncTaskStatuses.PULLING, 'taskFailedStatus'],
    [TaskStatuses.CANCELED, SyncTaskStatuses.PENDING, 'taskCanceledStatus'],
  ])(
    'lists a one-off %s sync at sync_state %s with its status',
    async (status, syncState, stringId) => {
      await renderPage([
        {
          ...syncSchedule({ status, lastFinishedStatus: status, syncState }),
          type: TaskTypes.SYNCPEERFULL,
          repeat: 0,
          clearable: true,
        },
      ]);

      expect(screen.getByTestId('task-status')).toHaveTextContent(
        new RegExp(`^${escapeRegExp(getTaskString(stringId))}$`),
      );
    },
  );

  it('shows the no-tasks message when a schedule that has never run is the only task', async () => {
    await renderPage([syncSchedule()]);

    expect(screen.getByText(emptyTasksMessage$())).toBeInTheDocument();
    expect(screen.queryByText(syncHeading())).not.toBeInTheDocument();
  });
});
