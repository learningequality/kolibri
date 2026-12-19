import { render, screen, fireEvent, waitFor } from '@testing-library/vue';
import '@testing-library/jest-dom';
import VueRouter from 'vue-router';
import client from 'kolibri/client';
import urls from 'kolibri/urls';
import { createTranslator } from 'kolibri/utils/i18n';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import useFacility from 'kolibri-common/composables/useFacility';
import { TaskStatuses } from 'kolibri-common/utils/syncTaskUtils';
import FacilityNameAndSyncStatus from 'kolibri-common/components/syncComponentSet/FacilityNameAndSyncStatus';
import {
  FACILITY_ID,
  FACILITY_NAME,
  syncSchedule,
} from 'kolibri-common/utils/__tests__/syncSchedule';
import makeStore from '../../../__tests__/utils/makeStore';
import SyncInterface from '../SyncInterface';

jest.mock('kolibri/client');
jest.mock('kolibri/urls');

const { sync$ } = createTranslator(SyncInterface.name, SyncInterface.$trs);
const { syncFailed$ } = createTranslator(
  FacilityNameAndSyncStatus.name,
  FacilityNameAndSyncStatus.$trs,
);

function makeFacility(overrides = {}) {
  return {
    id: FACILITY_ID,
    name: FACILITY_NAME,
    dataset: { registered: true },
    last_successful_sync: null,
    last_failed_sync: null,
    ...overrides,
  };
}

const failingRun = {
  startTask: () => Promise.resolve(syncSchedule({ hoursUntilNext: 0 })),
  retrieveTask: () => syncSchedule({ lastFinishedStatus: TaskStatuses.FAILED }),
};

function routeClient({
  startTask,
  retrieveTask = () => syncSchedule(),
  facility = () => makeFacility(),
}) {
  client.mockImplementation(({ url, method }) => {
    if (url.includes('task_list') && method === 'POST') {
      return startTask().then(data => ({ data }));
    }
    if (url.includes('task_detail')) {
      return Promise.resolve({ data: retrieveTask() });
    }
    if (url.includes('facility_detail')) {
      return Promise.resolve({ data: facility() });
    }
    return Promise.resolve({ data: [] });
  });
}

async function startSync() {
  await fireEvent.click(screen.getByRole('button', { name: sync$() }));
  const continueButton = await screen.findByRole('button', {
    name: coreStrings.continueAction$(),
  });
  await waitFor(() => expect(continueButton).toBeEnabled());
  await fireEvent.click(continueButton);
}

function expectSyncFailed() {
  return waitFor(() => expect(screen.getByTestId('sync-status')).toHaveTextContent(syncFailed$()));
}

function renderSyncInterface() {
  return render(SyncInterface, { store: makeStore(), router: new VueRouter() });
}

describe('SyncInterface', () => {
  beforeEach(async () => {
    urls.__echoUrls();
    routeClient(failingRun);
    await useFacility().setFacilityId(FACILITY_ID);
  });

  afterEach(() => {
    client.__reset();
  });

  it('shows a failed status when the sync task fails', async () => {
    renderSyncInterface();

    await startSync();

    await expectSyncFailed();
  });

  it('shows a failed status when the server rejects the sync start', async () => {
    routeClient({ startTask: () => Promise.reject(new Error('rejected')) });
    renderSyncInterface();

    await startSync();

    await expectSyncFailed();
  });

  it('clears the failed status after a later sync completes', async () => {
    renderSyncInterface();
    await startSync();
    await expectSyncFailed();

    const lastSuccessfulSync = new Date().toISOString();
    routeClient({
      startTask: () =>
        Promise.resolve(
          syncSchedule({ lastFinishedStatus: TaskStatuses.FAILED, hoursUntilNext: 0 }),
        ),
      retrieveTask: () =>
        syncSchedule({ lastFinishedStatus: TaskStatuses.COMPLETED, minutesAgo: 0 }),
      facility: () => makeFacility({ last_successful_sync: lastSuccessfulSync }),
    });
    await startSync();

    await waitFor(() => expect(screen.getByTestId('last-synced')).toBeInTheDocument());
    expect(screen.queryByTestId('sync-status')).not.toBeInTheDocument();
  });
});
