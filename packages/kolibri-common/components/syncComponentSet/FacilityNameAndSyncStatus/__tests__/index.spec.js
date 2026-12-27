import { render, screen, fireEvent } from '@testing-library/vue';
import VueRouter from 'vue-router';
import { createTranslator } from 'kolibri/utils/i18n';
import { now } from 'kolibri/utils/serverClock';
import { getTaskString } from 'kolibri-common/uiText/tasks';
import FacilityNameAndSyncStatus from '../index';

jest.mock('kolibri/utils/serverClock', () => ({
  now: jest.fn(),
}));

const { createSync$, neverSynced$, syncFailed$, syncing$, lastSync$, $formatRelative } =
  createTranslator(FacilityNameAndSyncStatus.name, FacilityNameAndSyncStatus.$trs);

const fixedNow = new Date('2022-06-26T13:00:00Z');
const FACILITY_NAME = 'Test facility';

function expectLastSyncedAt(datetime) {
  const relativeTime = $formatRelative(datetime, { now: fixedNow });
  expect(screen.getByTestId('last-synced')).toHaveTextContent(lastSync$({ relativeTime }));
}

const createFacility = overrides => ({
  name: FACILITY_NAME,
  dataset: { registered: false },
  last_successful_sync: null,
  last_failed_sync: null,
  ...overrides,
});

const renderComponent = (props, options = {}) =>
  render(FacilityNameAndSyncStatus, {
    props: {
      facility: createFacility(),
      goToRoute: {},
      ...props,
    },
    ...options,
  });

describe('FacilityNameAndSyncStatus', () => {
  beforeEach(() => {
    now.mockReturnValue(fixedNow);
  });

  it('shows the facility name and never-synced status when there is no sync history', () => {
    renderComponent();

    expect(screen.getByRole('heading', { level: 2, name: FACILITY_NAME })).toBeInTheDocument();
    expect(screen.getByTestId('sync-status')).toHaveTextContent(neverSynced$());
  });

  it('navigates to the supplied route when creating a sync schedule', async () => {
    const goToRoute = { name: 'create-sync-schedule' };
    const router = new VueRouter({
      mode: 'abstract',
      routes: [{ name: goToRoute.name, path: '/create-sync-schedule' }],
    });
    const push = jest.spyOn(router, 'push');
    renderComponent({ goToRoute }, { routes: router });

    await fireEvent.click(screen.getByRole('button', { name: createSync$() }));

    expect(push).toHaveBeenCalledWith(goToRoute);
  });

  it('shows syncing status and disables schedule creation while syncing', async () => {
    const goToRoute = { name: 'create-sync-schedule' };
    const router = new VueRouter({
      mode: 'abstract',
      routes: [{ name: goToRoute.name, path: '/create-sync-schedule' }],
    });
    const push = jest.spyOn(router, 'push');
    renderComponent({ isSyncing: true, goToRoute }, { routes: router });

    expect(screen.getByTestId('sync-status')).toHaveTextContent(syncing$());
    const createSyncButton = screen.getByRole('button', { name: createSync$() });
    expect(createSyncButton).toHaveAttribute('aria-disabled', 'true');
    await fireEvent.click(createSyncButton);
    expect(push).not.toHaveBeenCalled();
  });

  it('shows syncing status when the facility is syncing', () => {
    renderComponent({ facility: createFacility({ syncing: true }) });

    expect(screen.getByTestId('sync-status')).toHaveTextContent(syncing$());
    expect(screen.getByRole('button', { name: createSync$() })).toHaveAttribute(
      'aria-disabled',
      'true',
    );
  });

  it('shows removing status and disables schedule creation while deleting', () => {
    renderComponent({ isDeleting: true });

    expect(screen.getByTestId('sync-status')).toHaveTextContent(
      getTaskString('removingFacilityStatus'),
    );
    expect(screen.getByRole('button', { name: createSync$() })).toHaveAttribute(
      'aria-disabled',
      'true',
    );
  });

  it('shows a failed status instead of never-synced when the sync task fails', () => {
    renderComponent({ syncTaskHasFailed: true });

    expect(screen.getByTestId('sync-status')).toHaveTextContent(syncFailed$());
    expect(screen.getByTestId('sync-status')).not.toHaveTextContent(neverSynced$());
  });

  it('shows a failed status when the most recent sync attempt failed', () => {
    renderComponent({
      facility: createFacility({
        last_successful_sync: '2022-04-21T16:00:00Z',
        last_failed_sync: '2022-06-25T13:00:00Z',
      }),
    });

    expect(screen.getByTestId('sync-status')).toHaveTextContent(syncFailed$());
    expectLastSyncedAt('2022-04-21T16:00:00Z');
  });

  it('shows a failed status when the only sync attempt failed', () => {
    renderComponent({
      facility: createFacility({ last_failed_sync: '2022-06-25T13:00:00Z' }),
    });

    expect(screen.getByTestId('sync-status')).toHaveTextContent(syncFailed$());
    expect(screen.queryByTestId('last-synced')).not.toBeInTheDocument();
  });

  it('does not show a failed status when the last successful sync is more recent', () => {
    renderComponent({
      facility: createFacility({
        last_successful_sync: '2022-06-25T13:00:00Z',
        last_failed_sync: '2022-04-21T16:00:00Z',
      }),
    });

    expect(screen.queryByTestId('sync-status')).not.toBeInTheDocument();
    expectLastSyncedAt('2022-06-25T13:00:00Z');
  });

  it('shows a failed status when the sync task fails despite a more recent successful sync', () => {
    renderComponent({
      facility: createFacility({
        last_successful_sync: '2022-06-25T13:00:00Z',
        last_failed_sync: '2022-04-21T16:00:00Z',
      }),
      syncTaskHasFailed: true,
    });

    expect(screen.getByTestId('sync-status')).toHaveTextContent(syncFailed$());
    expectLastSyncedAt('2022-06-25T13:00:00Z');
  });
});
